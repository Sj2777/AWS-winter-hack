"""RS-10 organiser cluster and constraint route tests."""

from __future__ import annotations

import datetime as dt

import pytest
from app.config import Settings as AppSettings
from app.domain.models import Cluster, Event, Guest, Phase, Settings, Table
from app.domain.services import phase as phase_service
from app.main import create_app
from app.repo.base import ConditionFailed
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

EVENT_ID = "e_cluster001"
OWNER = {"X-Dev-User": "owner"}


def _event() -> Event:
    now = dt.datetime.now(dt.UTC)
    return Event(
        id=EVENT_ID,
        name="Cluster Event",
        date=None,
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=Settings(
            expectedGuests=20,
            defaultSeatsPerTable=10,
            phase=Phase.COLLECTING,
        ),
        tables=[
            Table(id="t_cluster001", label="T1", seats=10, tags=[]),
            Table(id="t_cluster002", label="T2", seats=10, tags=[]),
        ],
        blueprint=None,
        families=[],
        constraints=[],
    )


def _guest(guest_id: str, name: str) -> Guest:
    now = dt.datetime.now(dt.UTC)
    return Guest(
        id=guest_id,
        name=name,
        age=30,
        source="csv",
        status="invited",
        createdAt=now,
        updatedAt=now,
    )


def _client_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, InMemoryEventRepository, Event]:
    monkeypatch.setattr("app.main.seed_redesign_demo_event", lambda *args: None)
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)
    app = create_app(AppSettings(env="local", auth_mode="dev"))
    repo = InMemoryEventRepository()
    app.state.event_repo = repo
    event = _event()
    repo.create("owner", event)
    return TestClient(app), repo, event


def _cluster(repo: InMemoryEventRepository) -> Cluster:
    now = dt.datetime.now(dt.UTC)
    cluster = Cluster(
        id="c_cluster001",
        name="Family",
        ownerId="g_cluster001",
        createdAt=now,
    )
    repo.create_cluster(
        EVENT_ID,
        cluster,
        owner_id="g_cluster001",
        add_guest_ids=["g_cluster002"],
    )
    return cluster


def test_list_clusters_and_patch_closed_pin_null_and_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, event = _client_repo(monkeypatch)
    repo.put_guests(
        EVENT_ID,
        [
            _guest("g_cluster001", "Owner"),
            _guest("g_cluster002", "Member"),
        ],
    )
    _cluster(repo)

    listed = client.get(
        f"/api/v1/events/{EVENT_ID}/clusters",
        headers=OWNER,
    )
    assert listed.status_code == 200
    assert listed.json()[0]["members"][0]["name"] == "Owner"
    assert listed.json()[0]["members"][1]["name"] == "Member"

    before = repo.get(EVENT_ID)
    assert before is not None
    closed = client.patch(
        f"/api/v1/events/{EVENT_ID}/clusters/c_cluster001",
        headers=OWNER,
        json={"closed": True},
    )
    assert closed.status_code == 200
    assert closed.json()["closed"] is True
    assert repo.get(EVENT_ID).event.revision == before.event.revision

    pin = client.patch(
        f"/api/v1/events/{EVENT_ID}/clusters/c_cluster001",
        headers=OWNER,
        json={"pinnedTableId": "t_cluster001"},
    )
    assert pin.status_code == 200
    assert pin.json()["pinnedTableId"] == "t_cluster001"
    assert repo.get(EVENT_ID).event.revision == before.event.revision + 1

    invalid = client.patch(
        f"/api/v1/events/{EVENT_ID}/clusters/c_cluster001",
        headers=OWNER,
        json={"pinnedTableId": "t_missing01"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    clear = client.patch(
        f"/api/v1/events/{EVENT_ID}/clusters/c_cluster001",
        headers=OWNER,
        json={"pinnedTableId": None},
    )
    assert clear.status_code == 200
    assert clear.json()["pinnedTableId"] is None
    assert repo.get(EVENT_ID).event.revision == before.event.revision + 2


def test_cluster_version_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, _ = _client_repo(monkeypatch)
    repo.put_guests(
        EVENT_ID,
        [
            _guest("g_cluster001", "Owner"),
            _guest("g_cluster002", "Member"),
        ],
    )
    _cluster(repo)

    def fail(*args, **kwargs):
        raise ConditionFailed("version mismatch", reason="version_mismatch")

    monkeypatch.setattr(repo, "update_cluster", fail)
    response = client.patch(
        f"/api/v1/events/{EVENT_ID}/clusters/c_cluster001",
        headers=OWNER,
        json={"closed": True},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_constraints_valid_and_invalid_are_atomic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, _ = _client_repo(monkeypatch)
    repo.put_guests(
        EVENT_ID,
        [
            _guest("g_cluster001", "One"),
            _guest("g_cluster002", "Two"),
        ],
    )

    before = repo.get(EVENT_ID)
    assert before is not None
    valid = client.put(
        f"/api/v1/events/{EVENT_ID}/constraints",
        headers=OWNER,
        json=[
            {
                "id": "c_constraint01",
                "type": "keep_apart",
                "memberIds": ["g_cluster001", "g_cluster002"],
            }
        ],
    )
    assert valid.status_code == 200
    assert repo.get(EVENT_ID).event.revision == before.event.revision + 1

    invalid_payloads = [
        [
            {
                "id": "c_constraint02",
                "type": "keep_apart",
                "memberIds": ["g_cluster001", "g_cluster001"],
            }
        ],
        [
            {
                "id": "c_constraint03",
                "type": "keep_apart",
                "memberIds": ["g_cluster001", "g_cluster999"],
            }
        ],
        [
            {
                "id": "c_constraint04",
                "type": "bad",
                "memberIds": ["g_cluster001", "g_cluster002"],
            }
        ],
    ]
    for payload in invalid_payloads:
        response = client.put(
            f"/api/v1/events/{EVENT_ID}/constraints",
            headers=OWNER,
            json=payload,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
        stored = repo.get(EVENT_ID)
        assert stored is not None
        assert [item.id for item in stored.event.constraints] == [
            "c_constraint01"
        ]


def test_pinned_cluster_is_honoured_by_fresh_generate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, event = _client_repo(monkeypatch)
    repo.put_guests(
        EVENT_ID,
        [
            _guest("g_cluster001", "Owner"),
            _guest("g_cluster002", "Member"),
        ],
    )
    cluster = _cluster(repo)
    repo.update_cluster(
        EVENT_ID,
        cluster.id,
        {"pinnedTableId": "t_cluster001"},
        expected_version=0,
    )
    phase_service.change_phase(repo, event, "freeze")

    generated = client.post(
        f"/api/v1/events/{EVENT_ID}/plans",
        headers=OWNER,
    )
    assert generated.status_code == 200
    assignments = {
        assignment["memberId"]: assignment["tableId"]
        for assignment in generated.json()["assignments"]
    }
    assert assignments["g_cluster001"] == "t_cluster001"
    assert assignments["g_cluster002"] == "t_cluster001"
