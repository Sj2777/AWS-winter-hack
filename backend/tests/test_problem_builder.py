"""Tests for BE-12 problem builder and debug/problem route."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import jsonschema
import yaml
from app.config import Settings
from app.domain.models import (
    Constraint,
    Event,
    Family,
    Member,
    Position,
    Table,
)
from app.domain.models import Settings as EventSettings
from app.domain.services.problem_builder import build_problem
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


def test_build_problem_empty_event() -> None:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    ev = Event(
        id="e_123456",
        name="Empty",
        date=None,
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=EventSettings(expectedGuests=None, defaultSeatsPerTable=10),
        tables=[],
        blueprint=None,
        families=[],
        constraints=[],
    )
    problem = build_problem(ev, Settings(env="local", auth_mode="dev"))
    _validate_openapi_schema("LegacyProblemInput", problem)
    assert problem == {
        "families": [],
        "constraints": [],
        "tables": [],
        "settings": {"seniorAge": 60},
        "params": {"timeLimitSec": 15, "seed": 42},
    }


def test_build_problem_populated_with_custom_config() -> None:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    ev = Event(
        id="e_123456",
        name="Populated",
        date=None,
        revision=2,
        createdAt=now,
        updatedAt=now,
        settings=EventSettings(expectedGuests=2, defaultSeatsPerTable=10),
        tables=[
            Table(
                id="t_111111",
                label="Table 1",
                seats=10,
                tags=["warm"],
                position=Position(x=0.25, y=0.75),
            ),
            Table(id="t_222222", label="Table 2", seats=8, tags=[]),
        ],
        blueprint=None,
        families=[
            Family(
                id="f_111111",
                name="Sharma",
                members=[
                    Member(
                        id="m_111111",
                        name="Ramesh",
                        age=70,
                        uncertain=False,
                        wheelchair=False,
                    ),
                    Member(
                        id="m_222222",
                        name="Suresh",
                        age=40,
                        uncertain=True,
                        wheelchair=True,
                    ),
                ],
            )
        ],
        constraints=[
            Constraint(id="c_111111", type="keep_apart", memberIds=["m_111111", "m_222222"]),
        ],
    )
    settings = Settings(
        env="local",
        auth_mode="dev",
        senior_age=65,
        solver_time_limit_sec=30,
        solver_seed=7,
    )
    problem = build_problem(ev, settings)
    _validate_openapi_schema("LegacyProblemInput", problem)
    assert problem["settings"] == {"seniorAge": 65}
    assert problem["params"] == {"timeLimitSec": 30, "seed": 7}
    assert problem["tables"] == [
        {"id": "t_111111", "seats": 10, "tags": ["warm"], "position": {"x": 0.25, "y": 0.75}},
        {"id": "t_222222", "seats": 8, "tags": []},
    ]


def test_build_problem_matches_solver_input_example() -> None:
    event_raw = json.loads((EXAMPLES_DIR / "event-full.json").read_text(encoding="utf-8"))
    expected = json.loads((EXAMPLES_DIR / "solver-input.example.json").read_text(encoding="utf-8"))

    ev = Event.model_validate(event_raw)
    problem = build_problem(ev, Settings(env="local", auth_mode="dev"))
    _validate_openapi_schema("LegacyProblemInput", problem)
    assert problem == expected


def test_debug_problem_route_enabled_and_disabled() -> None:
    # 1. DEBUG_ROUTES=false (default) -> 404 even for valid owner & event
    app_off = create_app(Settings(env="local", auth_mode="dev", debug_routes=False))
    app_off.state.event_repo = InMemoryEventRepository()
    client_off = TestClient(app_off)
    headers_a = {"X-Dev-User": "user-a"}
    ev_off = client_off.post("/api/v1/events", headers=headers_a, json={"name": "Off"}).json()["id"]
    resp_off = client_off.get(f"/api/v1/events/{ev_off}/debug/problem", headers=headers_a)
    assert resp_off.status_code == 404
    _validate_openapi_schema("ErrorResponse", resp_off.json())
    assert resp_off.json()["error"]["code"] == "not_found"

    # 2. DEBUG_ROUTES=true -> 200 for owner, 404 for non-owner/missing, 401 when unauth
    app_on = create_app(Settings(env="local", auth_mode="dev", debug_routes=True))
    app_on.state.event_repo = InMemoryEventRepository()
    client_on = TestClient(app_on)
    headers_b = {"X-Dev-User": "user-b"}
    ev_on = client_on.post("/api/v1/events", headers=headers_a, json={"name": "On"}).json()["id"]

    assert client_on.get(f"/api/v1/events/{ev_on}/debug/problem").status_code == 401
    assert (
        client_on.get(f"/api/v1/events/{ev_on}/debug/problem", headers=headers_b).status_code == 404
    )
    assert (
        client_on.get("/api/v1/events/e_missing1/debug/problem", headers=headers_a).status_code
        == 404
    )

    ok = client_on.get(f"/api/v1/events/{ev_on}/debug/problem", headers=headers_a)
    assert ok.status_code == 200
    _validate_openapi_schema("LegacyProblemInput", ok.json())
    assert ok.json()["settings"] == {"seniorAge": 60}
    assert ok.json()["params"] == {"timeLimitSec": 15, "seed": 42}
