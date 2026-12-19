"""Tests for BE-10 readiness computation and GET /events/{id}/readiness."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import jsonschema
import yaml
from app.config import Settings
from app.domain.models import Event, Family, Member, Table
from app.domain.models import Settings as EventSettings
from app.domain.services.readiness import compute_readiness
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_DIR = REPO_ROOT / "contracts" / "examples"
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi.yaml"
_OPENAPI_SPEC: dict[str, Any] = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))


def _validate_openapi_schema(schema_name: str, payload: Any) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$ref": f"#/components/schemas/{schema_name}",
        "components": _OPENAPI_SPEC["components"],
    }
    jsonschema.validate(instance=payload, schema=schema)


def _make_event(
    *,
    tables: list[Table] | None = None,
    families: list[Family] | None = None,
    expected_guests: int | None = None,
    revision: int = 1,
) -> Event:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    return Event(
        id="e_123456",
        name="Readiness Test",
        date=None,
        revision=revision,
        createdAt=now,
        updatedAt=now,
        settings=EventSettings(expectedGuests=expected_guests, defaultSeatsPerTable=10),
        tables=tables if tables is not None else [],
        blueprint=None,
        families=families if families is not None else [],
        constraints=[],
    )


def _members(
    count: int, *, age: int = 30, uncertain: bool = False, wheelchair: bool = False
) -> list[Member]:
    return [
        Member(
            id=f"m_{i:06d}",
            name=f"Guest {i}",
            age=age,
            uncertain=uncertain,
            wheelchair=wheelchair,
        )
        for i in range(count)
    ]


def test_event_full_matches_readiness_example_and_openapi() -> None:
    event_raw = json.loads((EXAMPLES_DIR / "event-full.json").read_text(encoding="utf-8"))
    expected_readiness = json.loads((EXAMPLES_DIR / "readiness.json").read_text(encoding="utf-8"))

    event = Event.model_validate(event_raw)
    result = compute_readiness(event).model_dump(mode="json", by_alias=True)
    _validate_openapi_schema("Readiness", result)
    assert result == expected_readiness


def test_empty_event_fires_no_tables_and_no_guests() -> None:
    r = compute_readiness(_make_event())
    codes = {issue.code: issue.severity for issue in r.issues}

    assert r.ready is False
    assert codes == {"no_tables": "error", "no_guests": "error"}
    assert r.counts.members == 0
    assert r.capacity.tables == 0


def test_ages_59_and_60_and_warm_accessible_dual_tag_table() -> None:
    ev = _make_event(
        tables=[
            Table(id="t_000001", label="Dual", seats=10, tags=["warm", "accessible"]),
        ],
        families=[
            Family(
                id="f_000001",
                name="Test",
                members=[
                    Member(
                        id="m_000001",
                        name="SecretFiftyNine",
                        age=59,
                        uncertain=False,
                        wheelchair=False,
                    ),
                    Member(
                        id="m_000002", name="SecretSixty", age=60, uncertain=True, wheelchair=True
                    ),
                ],
            )
        ],
        expected_guests=2,
    )
    r = compute_readiness(ev)

    assert r.counts.members == 2
    assert r.counts.confirmed == 1
    assert r.counts.uncertain == 1
    assert r.counts.seniors == 1
    assert r.counts.wheelchair == 1
    assert r.capacity.warm_tables == 1
    assert r.capacity.warm_seats == 10
    assert r.capacity.accessible_tables == 1
    assert r.capacity.accessible_seats == 10
    assert r.issues == []
    assert r.ready is True


def test_over_capacity_with_uncertain_members_and_members_equals_seats() -> None:
    # 10 seats, 10 members (2 uncertain -> still hold seats!) -> not over_capacity, low_buffer fires
    ev_equal = _make_event(
        tables=[Table(id="t_000001", label="T1", seats=10, tags=[])],
        families=[
            Family(id="f_000001", name="F1", members=_members(8) + _members(2, uncertain=True)),
        ],
    )
    # Fix duplicate member IDs across the two slices
    ev_equal.families[0].members[8].id = "m_100008"
    ev_equal.families[0].members[9].id = "m_100009"

    r_eq = compute_readiness(ev_equal)
    assert [i.code for i in r_eq.issues] == ["low_buffer"]
    assert r_eq.ready is True

    # 10 seats, 11 members -> over_capacity, and low_buffer must NOT fire
    ev_over = _make_event(
        tables=[Table(id="t_000001", label="T1", seats=10, tags=[])],
        families=[Family(id="f_000001", name="F1", members=_members(11))],
    )
    r_over = compute_readiness(ev_over)
    assert [i.code for i in r_over.issues] == ["over_capacity"]
    assert r_over.ready is False


def test_low_buffer_5_percent_boundary_integer_maths() -> None:
    tables_100 = [Table(id=f"t_{i:06d}", label=f"T{i}", seats=25, tags=[]) for i in range(4)]

    def make_with_count(n: int) -> Event:
        fams = [Family(id=f"f_{f:06d}", name=f"F{f}", members=_members(25)) for f in range(n // 25)]
        # Make member IDs globally unique across families
        idx = 0
        for fam in fams:
            for m in fam.members:
                m.id = f"m_{idx:06d}"
                idx += 1
        rem = n % 25
        if rem:
            rem_members = _members(rem)
            for m in rem_members:
                m.id = f"m_{idx:06d}"
                idx += 1
            fams.append(Family(id="f_rem001", name="Rem", members=rem_members))
        return _make_event(tables=tables_100, families=fams)

    # 94 members / 100 seats -> 6% free (above 5%) -> no low_buffer
    assert compute_readiness(make_with_count(94)).issues == []
    # 95 members / 100 seats -> 5% free (exact boundary) -> no low_buffer
    assert compute_readiness(make_with_count(95)).issues == []
    # 96 members / 100 seats -> 4% free (below 5%) -> low_buffer fires
    r_96 = compute_readiness(make_with_count(96))
    assert [(i.code, i.severity) for i in r_96.issues] == [("low_buffer", "info")]


def test_all_warning_and_info_issues_fire_literally_without_guest_names() -> None:
    ev = _make_event(
        tables=[Table(id="t_000001", label="T1", seats=20, tags=[])],
        families=[
            Family(
                id="f_000001",
                name="SecretFamilyName",
                members=[
                    Member(
                        id="m_000001",
                        name="SecretSeniorWheelchair",
                        age=70,
                        uncertain=False,
                        wheelchair=True,
                    )
                ],
            )
        ],
        expected_guests=10,
    )
    r = compute_readiness(ev)
    assert [(i.code, i.severity) for i in r.issues] == [
        ("expected_guests_mismatch", "warning"),
        ("no_accessible_tables", "warning"),
        ("no_warm_tables", "info"),
    ]
    assert r.ready is True
    for issue in r.issues:
        assert "Secret" not in issue.message


def test_readiness_endpoint_auth_ownership_and_config_constants() -> None:
    app = create_app(Settings(env="local", auth_mode="dev", senior_age=65, low_buffer_pct=10))
    app.state.event_repo = InMemoryEventRepository()
    client = TestClient(app)
    headers_a = {"X-Dev-User": "user-a"}
    headers_b = {"X-Dev-User": "user-b"}

    event_id = client.post("/api/v1/events", headers=headers_a, json={"name": "R"}).json()["id"]
    client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers_a, "If-Match": "0"},
        json={
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [{"id": "t_111111", "label": "T1", "seats": 10, "tags": []}],
        },
    )
    client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers_a, "If-Match": "1"},
        json={
            "families": [
                {
                    "id": "f_111111",
                    "name": "Fam",
                    "members": [
                        {
                            "id": "m_111111",
                            "name": "Age62",
                            "age": 62,
                            "uncertain": False,
                            "wheelchair": False,
                        }
                    ],
                }
            ],
            "constraints": [],
        },
    )

    # 401 without auth
    assert client.get(f"/api/v1/events/{event_id}/readiness").status_code == 401
    # 404 for non-owner & missing
    assert client.get(f"/api/v1/events/{event_id}/readiness", headers=headers_b).status_code == 404
    assert client.get("/api/v1/events/e_missing1/readiness", headers=headers_a).status_code == 404

    # Legacy family guests are no longer read: readiness uses redesign guests.
    resp = client.get(f"/api/v1/events/{event_id}/readiness", headers=headers_a)
    assert resp.status_code == 200
    body = resp.json()
    _validate_openapi_schema("Readiness", body)
    assert body["revision"] == 2
    assert body["counts"]["members"] == 0
    assert body["ready"] is False
    assert "no_guests" in {issue["code"] for issue in body["issues"]}
