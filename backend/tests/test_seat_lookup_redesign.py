"""Guest seat lookup against published plans and real guest auth."""

from __future__ import annotations

import datetime as dt

import pytest
from app.auth.guest_token import sign_guest_token
from app.config import Settings as AppSettings
from app.domain.models import (
    Cluster,
    Event,
    Guest,
    Phase,
    Position,
    Settings,
    Table,
)
from app.domain.services import phase as phase_service
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

OWNER = {"X-Dev-User": "planner"}
EVENT_ID = "e_seat001"
GUEST_IDS = {
    "one": "g_seat0001",
    "two": "g_seat0002",
    "low": "g_seat0003",
    "four": "g_seat0004",
    "prepub": "g_seat0005",
    "rejected": "g_seat0006",
    "added": "g_seat0007",
}


def _event(
    event_id: str,
    *,
    phase: Phase = Phase.COLLECTING,
    table2_seats: int = 2,
) -> Event:
    now = dt.datetime.now(dt.UTC)
    return Event(
        id=event_id,
        name="Seat Test",
        date=None,
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=Settings(
            expectedGuests=7,
            defaultSeatsPerTable=2,
            bufferSeats=0,
            phase=phase,
        ),
        tables=[
            Table(
                id="t_seat001",
                label="Table One",
                seats=2,
                tags=[],
                position=Position(x=0.2, y=0.5),
            ),
            Table(
                id="t_seat002",
                label="Table Two",
                seats=table2_seats,
                tags=[],
                position=Position(x=0.8, y=0.5),
            ),
        ],
        blueprint=None,
        families=[],
        constraints=[],
    )


def _guest(guest_id: str, name: str, status: str) -> Guest:
    now = dt.datetime.now(dt.UTC)
    return Guest(
        id=guest_id,
        name=name,
        age=30,
        source="csv",
        status=status,
        createdAt=now,
        updatedAt=now,
    )


def _client_repo(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, InMemoryEventRepository]:
    monkeypatch.setattr("app.main.seed_redesign_demo_event", lambda *args: None)
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)
    app = create_app(AppSettings(env="local", auth_mode="dev"))
    repo = InMemoryEventRepository()
    app.state.event_repo = repo
    return TestClient(app), repo


def _create_event(
    repo: InMemoryEventRepository,
    event_id: str,
    *,
    table2_seats: int = 2,
) -> Event:
    event = _event(event_id, table2_seats=table2_seats)
    repo.create("planner", event)
    return event


def _claim(client: TestClient, event_id: str, guest_id: str) -> str:
    response = client.post(
        f"/api/v1/public/events/{event_id}/guests/{guest_id}/claim",
        json={"phone": "+911234567890"},
    )
    assert response.status_code == 201
    return response.json()["guestToken"]


def _setup_published(
    client: TestClient,
    repo: InMemoryEventRepository,
    *,
    table2_seats: int = 2,
) -> dict[str, str]:
    event = _create_event(repo, EVENT_ID, table2_seats=table2_seats)
    guests = [
        _guest(GUEST_IDS["one"], "Asha", "invited"),
        _guest(GUEST_IDS["two"], "Bina", "invited"),
        _guest(GUEST_IDS["low"], "Low Guest", "pending"),
        _guest(GUEST_IDS["four"], "Cara", "invited"),
        _guest(GUEST_IDS["prepub"], "Eva", "invited"),
        _guest(GUEST_IDS["rejected"], "Rejected Guest", "rejected"),
    ]
    repo.put_guests(EVENT_ID, guests)
    now = dt.datetime.now(dt.UTC)
    repo.create_cluster(
        EVENT_ID,
        Cluster(
            id="c_seat001",
            name="Pair",
            ownerId=GUEST_IDS["one"],
            createdAt=now,
        ),
        GUEST_IDS["one"],
        [GUEST_IDS["two"]],
    )

    tokens = {
        key: _claim(client, EVENT_ID, guest_id)
        for key, guest_id in GUEST_IDS.items()
        if key != "added"
    }
    phase_service.change_phase(repo, event, "freeze")
    generate = client.post(
        f"/api/v1/events/{EVENT_ID}/plans",
        headers=OWNER,
    )
    assert generate.status_code == 200
    publish = client.post(
        f"/api/v1/events/{EVENT_ID}/publish",
        headers=OWNER,
    )
    assert publish.status_code == 200
    return tokens


def _seat(client: TestClient, event_id: str, token: str) -> tuple[int, dict]:
    response = client.get(
        f"/api/v1/public/events/{event_id}/seat",
        headers={"X-Guest-Token": token},
    )
    return response.status_code, response.json()


def test_seat_lookup_published_plan_and_names_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    tokens = _setup_published(client, repo)

    status, body = _seat(client, EVENT_ID, tokens["one"])
    assert status == 200
    assert body["status"] == "seated"
    assert body["tableLabel"] == "Table One"
    assert body["tablemates"] == [{"name": "Bina"}]
    assert all(set(item) == {"name"} for item in body["tablemates"])

    status, body = _seat(client, EVENT_ID, tokens["low"])
    assert status == 200
    assert body == {
        "status": "unseated",
        "tableId": None,
        "tableLabel": None,
        "tablemates": [],
    }

    status, body = _seat(client, EVENT_ID, tokens["rejected"])
    assert status == 200
    assert body["status"] == "rejected"


def test_added_guest_unseated_and_not_published(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    tokens = _setup_published(client, repo)

    now = dt.datetime.now(dt.UTC)
    added = _guest(GUEST_IDS["added"], "Added Guest", "invited")
    added = added.model_copy(update={"claimed_at": now})
    repo.put_guests(EVENT_ID, [added])
    added_token = sign_guest_token(
        GUEST_IDS["added"],
        EVENT_ID,
        AppSettings(env="local", auth_mode="dev").guest_token_secret,
    )
    status, body = _seat(client, EVENT_ID, added_token)
    assert status == 200
    assert body["status"] == "unseated"

    _create_event(repo, "e_noplan001")
    repo.put_guests(
        "e_noplan001",
        [_guest("g_noplan001", "No Plan", "invited")],
    )
    no_plan_token = _claim(client, "e_noplan001", "g_noplan001")
    status, body = _seat(client, "e_noplan001", no_plan_token)
    assert status == 409
    assert body["error"]["code"] == "conflict"
    assert "not_published" in body["error"]["message"]

    assert tokens["one"]


def test_token_event_mismatch_and_missing_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    tokens = _setup_published(client, repo)
    _create_event(repo, "e_other001")

    mismatch = client.get(
        "/api/v1/public/events/e_other001/seat",
        headers={"X-Guest-Token": tokens["one"]},
    )
    assert mismatch.status_code == 401
    assert mismatch.json()["error"]["code"] == "guest_token_required"

    missing = client.get("/api/v1/public/events/e_other001/seat")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "guest_token_required"


def test_latest_move_does_not_change_published_seat_until_republish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    tokens = _setup_published(client, repo, table2_seats=4)

    before = _seat(client, EVENT_ID, tokens["one"])
    assert before[1]["tableId"] == "t_seat001"

    move = client.post(
        f"/api/v1/events/{EVENT_ID}/plan/move",
        headers=OWNER,
        json={"guestId": GUEST_IDS["one"], "tableId": "t_seat002"},
    )
    assert move.status_code == 200

    after_move = _seat(client, EVENT_ID, tokens["one"])
    assert after_move[1]["tableId"] == "t_seat001"

    publish = client.post(
        f"/api/v1/events/{EVENT_ID}/publish",
        headers=OWNER,
    )
    assert publish.status_code == 200
    after_publish = _seat(client, EVENT_ID, tokens["one"])
    assert after_publish[1]["tableId"] == "t_seat002"
    assert after_publish[1]["tablemates"] == [
        {"name": "Cara"},
        {"name": "Eva"},
        {"name": "Low Guest"},
    ]
