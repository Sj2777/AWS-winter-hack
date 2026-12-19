"""RS-9 walk-in, plus-one, and organiser queue route tests."""

from __future__ import annotations

import datetime as dt

import pytest
from app.config import Settings as AppSettings
from app.domain.models import Cluster, Event, Guest, Phase, Settings, Table
from app.domain.services import phase as phase_service
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

EVENT_ID = "e_queue001"
OWNER = {"X-Dev-User": "owner"}
OTHER = {"X-Dev-User": "other"}


def _event(
    *,
    sponsor_limit: int = 2,
    max_cluster_size: int = 12,
) -> Event:
    now = dt.datetime.now(dt.UTC)
    return Event(
        id=EVENT_ID,
        name="Queue Event",
        date=None,
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=Settings(
            expectedGuests=20,
            defaultSeatsPerTable=10,
            sponsorLimit=sponsor_limit,
            maxClusterSize=max_cluster_size,
            phase=Phase.COLLECTING,
        ),
        tables=[
            Table(id="t_queue001", label="T1", seats=10, tags=[]),
        ],
        blueprint=None,
        families=[],
        constraints=[],
    )


def _guest(
    guest_id: str,
    name: str,
    *,
    source: str = "csv",
    status: str = "invited",
    sponsor_id: str | None = None,
) -> Guest:
    now = dt.datetime.now(dt.UTC)
    return Guest(
        id=guest_id,
        name=name,
        age=30,
        source=source,
        status=status,
        sponsorId=sponsor_id,
        createdAt=now,
        updatedAt=now,
    )


def _client_repo(
    monkeypatch: pytest.MonkeyPatch,
    *,
    sponsor_limit: int = 2,
    max_cluster_size: int = 12,
) -> tuple[TestClient, InMemoryEventRepository, Event]:
    monkeypatch.setattr("app.main.seed_redesign_demo_event", lambda *args: None)
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)
    app = create_app(AppSettings(env="local", auth_mode="dev"))
    repo = InMemoryEventRepository()
    app.state.event_repo = repo
    event = _event(
        sponsor_limit=sponsor_limit,
        max_cluster_size=max_cluster_size,
    )
    repo.create("owner", event)
    return TestClient(app), repo, event


def _claim(client: TestClient, guest_id: str) -> str:
    response = client.post(
        f"/api/v1/public/events/{EVENT_ID}/guests/{guest_id}/claim",
        json={"phone": "+911234567890"},
    )
    assert response.status_code == 201
    return response.json()["guestToken"]


def _plusone(
    client: TestClient,
    token: str,
    name: str,
) -> dict:
    response = client.post(
        f"/api/v1/public/events/{EVENT_ID}/plusones",
        headers={"X-Guest-Token": token},
        json={"name": name, "age": 25},
    )
    assert response.status_code == 201
    return response.json()


def test_walkin_success_duplicate_normalization_and_frozen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, event = _client_repo(monkeypatch)
    repo.put_guests(EVENT_ID, [_guest("g_queue001", "Asha Mehta")])

    created = client.post(
        f"/api/v1/public/events/{EVENT_ID}/walkins",
        json={"name": "  New   Guest ", "age": 30, "phone": "+911234567890"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["guestToken"] and body["pin"]
    guest = repo.get_guest(EVENT_ID, body["guestId"])
    assert guest is not None
    assert guest.name == "New Guest"
    assert guest.status == "pending"
    assert guest.source == "walkin"

    duplicate = client.post(
        f"/api/v1/public/events/{EVENT_ID}/walkins",
        json={"name": "  ASHA   MEHTA ", "age": 30, "phone": "+911234567890"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["message"] == "name_on_list"
    assert duplicate.json()["error"]["details"]["guestId"] == "g_queue001"

    phase_service.change_phase(repo, event, "freeze")
    frozen = client.post(
        f"/api/v1/public/events/{EVENT_ID}/walkins",
        json={"name": "Another Guest", "age": 30, "phone": "+911234567890"},
    )
    assert frozen.status_code == 409
    assert frozen.json()["error"]["code"] == "phase_closed"


def test_plusone_success_limit_rejected_not_counted_and_pending_sponsor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, _ = _client_repo(monkeypatch, sponsor_limit=1)
    sponsor = _guest("g_queue002", "Sponsor")
    pending = _guest("g_queue003", "Pending Sponsor", status="pending")
    repo.put_guests(EVENT_ID, [sponsor, pending])
    sponsor_token = _claim(client, sponsor.id)
    pending_token = _claim(client, pending.id)

    first = _plusone(client, sponsor_token, "First Plus")
    assert first["source"] == "plusone"
    assert first["status"] == "pending"
    assert first["sponsorId"] == sponsor.id
    assert "pin" not in first and "guestToken" not in first

    repo.update_guest(EVENT_ID, first["id"], {"status": "rejected"})
    second = _plusone(client, sponsor_token, "Second Plus")
    assert second["status"] == "pending"
    over = client.post(
        f"/api/v1/public/events/{EVENT_ID}/plusones",
        headers={"X-Guest-Token": sponsor_token},
        json={"name": "Third Plus", "age": 20},
    )
    assert over.status_code == 409
    assert over.json()["error"]["message"] == "sponsor_limit_reached"

    denied = client.post(
        f"/api/v1/public/events/{EVENT_ID}/plusones",
        headers={"X-Guest-Token": pending_token},
        json={"name": "Denied Plus", "age": 20},
    )
    assert denied.status_code == 409
    assert denied.json()["error"]["message"] == "sponsor_not_confirmed"


def test_queue_grouping_cluster_full_and_owner_denial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, event = _client_repo(monkeypatch)
    sponsor = _guest("g_queue004", "Sponsor")
    plusone = _guest(
        "g_queue005",
        "Pending Plus",
        source="plusone",
        status="pending",
        sponsor_id=sponsor.id,
    )
    walkin = _guest(
        "g_queue006",
        "Pending Walkin",
        source="walkin",
        status="pending",
    )
    repo.put_guests(EVENT_ID, [sponsor, plusone, walkin])
    now = dt.datetime.now(dt.UTC)
    repo.create_cluster(
        EVENT_ID,
        Cluster(
            id="c_queue001",
            name="Sponsor Cluster",
            ownerId=sponsor.id,
            createdAt=now,
        ),
        sponsor.id,
        [],
    )
    repo.update_cluster(
        EVENT_ID,
        "c_queue001",
        {"closed": True},
        expected_version=0,
    )

    response = client.get(
        f"/api/v1/events/{EVENT_ID}/queue",
        headers=OWNER,
    )
    assert response.status_code == 200
    groups = response.json()
    sponsor_group = next(group for group in groups if group["sponsorId"] == sponsor.id)
    walkin_group = next(group for group in groups if group["sponsorId"] is None)
    assert sponsor_group["plusOneCount"] == 1
    assert sponsor_group["clusterFull"] is True
    assert walkin_group["sponsorName"] == "Walk-ins"
    assert all(
        "pin" not in guest and "guestToken" not in guest
        for group in groups
        for guest in group["guests"]
    )

    denied = client.get(
        f"/api/v1/events/{EVENT_ID}/queue",
        headers=OTHER,
    )
    assert denied.status_code == 404


def test_approve_plusone_auto_joins_and_full_cluster_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, _ = _client_repo(monkeypatch)
    sponsor = _guest("g_queue007", "Sponsor")
    plusone = _guest(
        "g_queue008",
        "Plus",
        source="plusone",
        status="pending",
        sponsor_id=sponsor.id,
    )
    repo.put_guests(EVENT_ID, [sponsor, plusone])

    approved = client.post(
        f"/api/v1/events/{EVENT_ID}/queue/decide",
        headers=OWNER,
        json={"guestIds": [plusone.id], "decision": "approve"},
    )
    assert approved.status_code == 200
    assert approved.json()["clusterFull"] == []
    assert repo.get_guest(EVENT_ID, plusone.id).cluster_id is not None

    client2, repo2, _ = _client_repo(monkeypatch, max_cluster_size=1)
    sponsor2 = _guest("g_queue009", "Sponsor 2")
    plusone2 = _guest(
        "g_queue010",
        "Plus 2",
        source="plusone",
        status="pending",
        sponsor_id=sponsor2.id,
    )
    repo2.put_guests(EVENT_ID, [sponsor2, plusone2])
    now = dt.datetime.now(dt.UTC)
    repo2.create_cluster(
        EVENT_ID,
        Cluster(
            id="c_queue002",
            name="Full",
            ownerId=sponsor2.id,
            createdAt=now,
        ),
        sponsor2.id,
        [],
    )
    full = client2.post(
        f"/api/v1/events/{EVENT_ID}/queue/decide",
        headers=OWNER,
        json={"guestIds": [plusone2.id], "decision": "approve"},
    )
    assert full.status_code == 200
    assert full.json()["clusterFull"] == [plusone2.id]
    assert repo2.get_guest(EVENT_ID, plusone2.id).status == "approved"
    assert repo2.get_guest(EVENT_ID, plusone2.id).cluster_id is None


def test_bad_id_changes_nothing_and_published_decide_stales_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo, event = _client_repo(monkeypatch)
    pending = _guest(
        "g_queue011",
        "Pending",
        source="walkin",
        status="pending",
    )
    repo.put_guests(EVENT_ID, [pending])

    bad = client.post(
        f"/api/v1/events/{EVENT_ID}/queue/decide",
        headers=OWNER,
        json={"guestIds": [pending.id, "g_queue999"], "decision": "approve"},
    )
    assert bad.status_code == 404
    assert repo.get_guest(EVENT_ID, pending.id).status == "pending"

    phase_service.change_phase(repo, event, "freeze")
    generate = client.post(f"/api/v1/events/{EVENT_ID}/plans", headers=OWNER)
    assert generate.status_code == 200
    publish = client.post(f"/api/v1/events/{EVENT_ID}/publish", headers=OWNER)
    assert publish.status_code == 200
    before = repo.get(EVENT_ID)
    assert before is not None

    decide = client.post(
        f"/api/v1/events/{EVENT_ID}/queue/decide",
        headers=OWNER,
        json={"guestIds": [pending.id], "decision": "reject"},
    )
    assert decide.status_code == 200
    after = repo.get(EVENT_ID)
    assert after is not None
    assert after.event.revision == before.event.revision + 1
    latest = client.get(
        f"/api/v1/events/{EVENT_ID}/plans/latest",
        headers=OWNER,
    )
    assert latest.json()["plan"]["stale"] is True
