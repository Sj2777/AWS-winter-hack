"""Redesign plan route tests against the real in-memory repository."""

from __future__ import annotations

import datetime as dt

import pytest
from app.api import plans as plans_api
from app.config import Settings
from app.domain.models import Guest, Phase, PlanAssignment
from app.domain.services import phase as phase_service
from app.domain.services.seed_redesign import (
    DEMO_EVENT_ID,
    seed_redesign_demo_event,
)
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

OWNER = {"X-Dev-User": "planner@shaadiseating.test"}
OTHER = {"X-Dev-User": "other-user"}


def _client_repo(
    monkeypatch: pytest.MonkeyPatch,
    *,
    senior_age: int = 60,
    solver_seed: int = 42,
) -> tuple[TestClient, InMemoryEventRepository]:
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)
    app = create_app(
        Settings(
            env="local",
            auth_mode="dev",
            senior_age=senior_age,
            solver_seed=solver_seed,
        )
    )
    repo = InMemoryEventRepository()
    app.state.event_repo = repo
    seed_redesign_demo_event(repo)
    return TestClient(app), repo


def _freeze(repo: InMemoryEventRepository) -> None:
    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    phase_service.change_phase(repo, stored.event, "freeze")


def _generate(client: TestClient) -> dict:
    response = client.post(f"/api/v1/events/{DEMO_EVENT_ID}/plans", headers=OWNER)
    assert response.status_code == 200
    return response.json()


def _publish(client: TestClient) -> dict:
    response = client.post(f"/api/v1/events/{DEMO_EVENT_ID}/publish", headers=OWNER)
    assert response.status_code == 200
    return response.json()


def test_generate_guard_ownership_and_phase_published(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)

    collecting = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plans",
        headers=OWNER,
    )
    assert collecting.status_code == 409
    assert collecting.json()["error"]["code"] == "phase_closed"

    draft_id = client.post(
        "/api/v1/events",
        headers=OWNER,
        json={"name": "Draft Event"},
    ).json()["id"]
    draft = client.post(
        f"/api/v1/events/{draft_id}/plans",
        headers=OWNER,
    )
    assert draft.status_code == 409

    forbidden = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plans",
        headers=OTHER,
    )
    assert forbidden.status_code == 404

    _freeze(repo)
    _generate(client)
    _publish(client)
    published = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plans",
        headers=OWNER,
    )
    assert published.status_code == 409
    assert published.json()["error"]["message"] == "phase_published"


def test_generate_stamps_revision_and_latest_reports_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    _freeze(repo)

    generated = _generate(client)
    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    assert stored.event.settings.phase is Phase.PLANNED
    assert generated["basedOnRevision"] == stored.event.revision
    assert generated["stale"] is False

    changed = stored.event.model_copy(
        update={
            "settings": stored.event.settings.model_copy(
                update={"expected_guests": 21}
            )
        }
    )
    repo.save_inputs(changed, stored.event.revision)
    latest = client.get(
        f"/api/v1/events/{DEMO_EVENT_ID}/plans/latest",
        headers=OWNER,
    )
    assert latest.status_code == 200
    assert latest.json()["plan"]["stale"] is True


def test_deadline_passed_collecting_phase_generates_and_plans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    deadline_passed = stored.event.model_copy(
        update={
            "settings": stored.event.settings.model_copy(
                update={
                    "deadline": dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1),
                    "phase": Phase.COLLECTING,
                }
            )
        }
    )
    repo.save_inputs(deadline_passed, stored.event.revision)

    generated = _generate(client)
    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    assert stored.event.settings.phase is Phase.PLANNED
    assert generated["basedOnRevision"] == stored.event.revision
    assert generated["stale"] is False


def test_publish_refuses_stale_then_publishes_fresh_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    _freeze(repo)
    _generate(client)

    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    changed = stored.event.model_copy(
        update={
            "settings": stored.event.settings.model_copy(
                update={"expected_guests": 21}
            )
        }
    )
    repo.save_inputs(changed, stored.event.revision)

    stale = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/publish",
        headers=OWNER,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["message"] == "stale"

    fresh = _generate(client)
    published = _publish(client)
    assert published["stale"] is False
    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    assert published["basedOnRevision"] == stored.event.revision
    assert fresh["basedOnRevision"] != published["basedOnRevision"]

    latest = repo.get_latest_plan(DEMO_EVENT_ID)
    published_plan = repo.get_published_plan(DEMO_EVENT_ID)
    assert latest is not None
    assert published_plan is not None
    assert published_plan == latest


def test_resolve_keeps_published_guests_and_places_new_guest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    _freeze(repo)
    _generate(client)
    _publish(client)

    published = repo.get_published_plan(DEMO_EVENT_ID)
    assert published is not None
    now = dt.datetime.now(dt.UTC)
    repo.put_guests(
        DEMO_EVENT_ID,
        [
            Guest(
                id="g_000000000021",
                name="New Guest",
                age=30,
                source="csv",
                status="invited",
                createdAt=now,
                updatedAt=now,
            )
        ],
    )

    response = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plans/resolve",
        headers=OWNER,
        json={"pinAll": True},
    )
    assert response.status_code == 200
    resolved = response.json()
    assignments = {
        assignment["memberId"]: assignment["tableId"]
        for assignment in resolved["assignments"]
    }
    published_assignments = {
        assignment.member_id: assignment.table_id
        for assignment in published.assignments
    }
    assert assignments.items() >= published_assignments.items()
    assert "g_000000000021" in assignments
    assert resolved["stale"] is False


def test_move_happy_no_seat_and_unknown_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    _freeze(repo)
    _generate(client)
    _publish(client)

    latest = repo.get_latest_plan(DEMO_EVENT_ID)
    assert latest is not None
    assignment = latest.assignments[0]
    target = next(
        table.id
        for table in repo.get(DEMO_EVENT_ID).event.tables
        if table.id != assignment.table_id
    )
    happy = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plan/move",
        headers=OWNER,
        json={"guestId": assignment.member_id, "tableId": target},
    )
    assert happy.status_code == 200
    assert happy.json()["plan"]["stale"] is False

    latest = repo.get_latest_plan(DEMO_EVENT_ID)
    assert latest is not None
    target_assignment = next(
        item for item in latest.assignments if item.table_id == target
    )
    moving_guest = next(
        item
        for item in latest.assignments
        if item.table_id != target
    )
    full_plan = latest.model_copy(
        update={
            "assignments": [
                PlanAssignment(
                    memberId=target_assignment.member_id,
                    tableId=target,
                    tentative=False,
                )
                for _ in range(10)
            ]
        }
    )
    repo.save_plan(DEMO_EVENT_ID, full_plan)
    no_seat = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plan/move",
        headers=OWNER,
        json={"guestId": moving_guest.member_id, "tableId": target},
    )
    assert no_seat.status_code == 409
    assert no_seat.json()["error"]["message"] == "no seat available"

    unknown_guest = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plan/move",
        headers=OWNER,
        json={"guestId": "g_000000000999", "tableId": target},
    )
    assert unknown_guest.status_code == 404

    unknown_table = client.post(
        f"/api/v1/events/{DEMO_EVENT_ID}/plan/move",
        headers=OWNER,
        json={"guestId": moving_guest.member_id, "tableId": "t_999999"},
    )
    assert unknown_table.status_code == 422


def test_builder_warnings_and_settings_reach_solver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(
        monkeypatch,
        senior_age=65,
        solver_seed=123,
    )
    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    tables = [table.model_copy(update={"position": None}) for table in stored.event.tables]
    changed = stored.event.model_copy(update={"tables": tables})
    repo.save_inputs(changed, stored.event.revision)
    _freeze(repo)

    captured: dict = {}
    original = plans_api.cluster_solver.solve_problem

    def capture(problem: dict) -> dict:
        captured["problem"] = problem
        return original(problem)

    monkeypatch.setattr(plans_api.cluster_solver, "solve_problem", capture)
    generated = _generate(client)

    assert "table_positions_generated" in generated["stats"]["notes"]
    assert captured["problem"]["settings"]["seniorAge"] == 65
    assert captured["problem"]["params"]["seed"] == 123
