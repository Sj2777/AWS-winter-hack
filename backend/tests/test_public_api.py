"""Tests for public no-login QR/code attendee endpoints."""

from __future__ import annotations

import pytest
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def disable_seed(monkeypatch):
    monkeypatch.setattr("app.main.seed_redesign_demo_event", lambda *args: None)
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)


def _make_dev_client() -> TestClient:
    app = create_app(Settings(env="local", auth_mode="dev"))
    return TestClient(app)


def _seed_event(client: TestClient) -> str:
    headers = {"X-Dev-User": "owner_1"}
    created = client.post("/api/v1/events", json={"name": "Winter Wedding"}, headers=headers)
    assert created.status_code == 201
    event_id = created.json()["id"]

    setup_res = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "0"},
        json={
            "settings": {"expectedGuests": 20, "defaultSeatsPerTable": 10},
            "tables": [
                {"id": "t_warm001", "label": "Fireside Table", "seats": 10, "tags": ["warm"]},
                {
                    "id": "t_acc0002",
                    "label": "Step-Free Table",
                    "seats": 10,
                    "tags": ["accessible"],
                },
            ],
        },
    )
    assert setup_res.status_code == 200

    guests_res = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "1"},
        json={
            "families": [
                {
                    "id": "f_sharma1",
                    "name": "Sharma",
                    "members": [
                        {
                            "id": "m_ramesh1",
                            "name": "Ramesh Sharma",
                            "age": 72,
                            "uncertain": False,
                            "wheelchair": False,
                        }
                    ],
                },
                {
                    "id": "f_khanna1",
                    "name": "Khanna",
                    "members": [
                        {
                            "id": "m_leela01",
                            "name": "Leela Khanna",
                            "age": 70,
                            "uncertain": False,
                            "wheelchair": True,
                        }
                    ],
                },
            ],
            "constraints": [],
        },
    )
    assert guests_res.status_code == 200
    return event_id


def test_public_event_overview_no_auth_required() -> None:
    client = _make_dev_client()
    event_id = _seed_event(client)

    res = client.get(f"/api/v1/public/events/{event_id}")
    assert res.status_code == 200
    body = res.json()

    assert body["eventId"] == event_id
    assert body["eventName"] == "Winter Wedding"
    assert len(body["halls"]) == 3
    assert [h["id"] for h in body["halls"]] == ["hall_sangeet", "hall_wedding", "hall_dinner"]
    assert any(item["status"] == "live" for item in body["schedule"])
    assert len(body["guestDirectory"]) == 2


def test_public_event_overview_missing_event_returns_404() -> None:
    client = _make_dev_client()
    res = client.get("/api/v1/public/events/e_missing1")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "not_found"


def test_public_seat_lookup_assigns_warm_and_accessible_tables() -> None:
    client = _make_dev_client()
    event_id = _seed_event(client)

    senior_res = client.get(
        f"/api/v1/public/events/{event_id}/seat",
        params={"memberId": "m_ramesh1", "hallId": "hall_wedding"},
    )
    assert senior_res.status_code == 200
    senior_body = senior_res.json()
    assert senior_body["tableId"] == "t_warm001"
    assert senior_body["tableLabel"] == "Fireside Table"
    assert senior_body["seatNumber"] == 1
    assert len(senior_body["navigationSteps"]) == 3

    wc_res = client.get(
        f"/api/v1/public/events/{event_id}/seat",
        params={"memberId": "m_leela01", "hallId": "hall_wedding"},
    )
    assert wc_res.status_code == 200
    assert wc_res.json()["tableId"] == "t_acc0002"


def test_public_seat_lookup_missing_member_returns_404() -> None:
    client = _make_dev_client()
    event_id = _seed_event(client)

    res = client.get(
        f"/api/v1/public/events/{event_id}/seat",
        params={"memberId": "m_unknown1", "hallId": "hall_wedding"},
    )
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "not_found"
