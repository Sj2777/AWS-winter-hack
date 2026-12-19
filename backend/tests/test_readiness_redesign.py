"""Targeted redesign readiness route tests."""

from __future__ import annotations

import datetime as dt

import pytest
from app.config import Settings as AppSettings
from app.domain.models import Event, Guest, Phase, Settings, Table
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

OWNER = {"X-Dev-User": "owner"}


def _event(event_id: str, tables: list[Table]) -> Event:
    now = dt.datetime.now(dt.UTC)
    return Event(
        id=event_id,
        name="Readiness",
        date=None,
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=Settings(
            expectedGuests=2,
            defaultSeatsPerTable=10,
            phase=Phase.COLLECTING,
        ),
        tables=tables,
        blueprint=None,
        families=[],
        constraints=[],
    )


def _guest(guest_id: str, *, wheelchair: bool = False) -> Guest:
    now = dt.datetime.now(dt.UTC)
    return Guest(
        id=guest_id,
        name=f"Guest {guest_id}",
        age=30,
        source="csv",
        status="invited",
        wheelchair=wheelchair,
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


def test_empty_event_returns_no_tables_and_no_guests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    repo.create("owner", _event("e_ready001", []))

    response = client.get(
        "/api/v1/events/e_ready001/readiness",
        headers=OWNER,
    )
    assert response.status_code == 200
    body = response.json()
    assert {"no_tables", "no_guests"} <= {
        issue["code"] for issue in body["issues"]
    }
    assert {
        issue["code"] for issue in body["issues"]
    } <= {
        "no_tables",
        "no_guests",
        "expected_guests_mismatch",
    }


def test_cluster_readiness_contract_codes_and_capacity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, repo = _client_repo(monkeypatch)
    event = _event(
        "e_ready002",
        [Table(id="t_ready001", label="T1", seats=1, tags=[])],
    )
    repo.create("owner", event)
    repo.put_guests(
        event.id,
        [
            _guest("g_ready001", wheelchair=True),
            _guest("g_ready002"),
        ],
    )

    response = client.get(
        f"/api/v1/events/{event.id}/readiness",
        headers=OWNER,
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"revision", "counts", "capacity", "issues", "ready"}
    assert set(body["counts"]) == {
        "families",
        "members",
        "confirmed",
        "uncertain",
        "seniors",
        "wheelchair",
    }
    assert set(body["capacity"]) == {
        "tables",
        "seats",
        "warmTables",
        "warmSeats",
        "accessibleTables",
        "accessibleSeats",
    }
    codes = {issue["code"] for issue in body["issues"]}
    assert codes <= {
        "no_tables",
        "no_guests",
        "over_capacity",
        "expected_guests_mismatch",
        "no_accessible_tables",
        "no_warm_tables",
        "few_warm_seats",
        "low_buffer",
    }
    assert {"over_capacity", "no_accessible_tables"} <= codes
