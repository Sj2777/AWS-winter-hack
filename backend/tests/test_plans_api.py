"""Tests for BE-11 plan stubs and PlanGenerator."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from app.config import Settings
from app.domain.models import (
    Event,
    Plan,
    PlanAssignment,
    PlanStats,
    is_plan_stale,
)
from app.domain.models import Settings as EventSettings
from app.errors import PlanGenerationUnavailableError
from app.main import create_app
from app.plans import NotAvailableGenerator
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


def _make_sample_plan(event_id: str = "e_123456", based_on_revision: int = 2) -> Plan:
    return Plan(
        id="p_abc123",
        eventId=event_id,
        version=1,
        basedOnRevision=based_on_revision,
        stale=False,
        assignments=[
            PlanAssignment(memberId="m_111111", tableId="t_111111", tentative=False),
        ],
        unseated=[],
        stats=PlanStats(status="optimal", objective=0.0, solveMs=12, notes=""),
    )


def test_not_available_generator_raises() -> None:
    gen = NotAvailableGenerator()
    with pytest.raises(PlanGenerationUnavailableError):
        gen.generate({"eventId": "e_123456"})


def test_is_plan_stale_computation() -> None:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    ev = Event(
        id="e_123456",
        name="Stale Test",
        date=None,
        revision=2,
        createdAt=now,
        updatedAt=now,
        settings=EventSettings(expectedGuests=None, defaultSeatsPerTable=10),
        tables=[],
        blueprint=None,
        families=[],
        constraints=[],
    )
    plan_same = _make_sample_plan(based_on_revision=2)
    plan_old = _make_sample_plan(based_on_revision=1)

    assert is_plan_stale(plan_same, ev) is False
    assert is_plan_stale(plan_old, ev) is True
    _validate_openapi_schema("Plan", plan_same.model_dump(mode="json", by_alias=True))


def test_post_and_get_latest_plans_auth_ownership_and_responses() -> None:
    app = create_app(Settings(env="local", auth_mode="dev"))
    client = TestClient(app)
    headers_a = {"X-Dev-User": "user-a"}
    headers_b = {"X-Dev-User": "user-b"}

    event_id = client.post("/api/v1/events", headers=headers_a, json={"name": "Plans"}).json()["id"]

    # 401 when unauthenticated
    assert client.post(f"/api/v1/events/{event_id}/plans").status_code == 401
    assert client.get(f"/api/v1/events/{event_id}/plans/latest").status_code == 401

    # 404 for non-owner and missing event
    for target in (event_id, "e_missing1"):
        r_post = client.post(f"/api/v1/events/{target}/plans", headers=headers_b)
        assert r_post.status_code == 404
        _validate_openapi_schema("ErrorResponse", r_post.json())

        r_get = client.get(f"/api/v1/events/{target}/plans/latest", headers=headers_b)
        assert r_get.status_code == 404
        _validate_openapi_schema("ErrorResponse", r_get.json())

    # Owner POST /plans -> 501 plan_generation_unavailable
    gen_resp = client.post(f"/api/v1/events/{event_id}/plans", headers=headers_a)
    assert gen_resp.status_code == 501
    _validate_openapi_schema("ErrorResponse", gen_resp.json())
    assert gen_resp.json()["error"]["code"] == "plan_generation_unavailable"
    assert gen_resp.json()["error"]["details"] == {}

    # Owner GET /plans/latest -> 200 {"plan": null}
    latest_resp = client.get(f"/api/v1/events/{event_id}/plans/latest", headers=headers_a)
    assert latest_resp.status_code == 200
    expected_none = json.loads((EXAMPLES_DIR / "plan-latest-none.json").read_text(encoding="utf-8"))
    assert latest_resp.json() == expected_none
    _validate_openapi_schema("LatestPlanResponse", latest_resp.json())

    # If a plan is present, GET /plans/latest computes stale from basedOnRevision != event.revision
    app.state.latest_plan = _make_sample_plan(event_id=event_id, based_on_revision=0)
    with_plan = client.get(f"/api/v1/events/{event_id}/plans/latest", headers=headers_a)
    assert with_plan.status_code == 200
    _validate_openapi_schema("LatestPlanResponse", with_plan.json())
    assert with_plan.json()["plan"]["stale"] is False

    app.state.latest_plan = _make_sample_plan(event_id=event_id, based_on_revision=99)
    with_stale_plan = client.get(f"/api/v1/events/{event_id}/plans/latest", headers=headers_a)
    assert with_stale_plan.status_code == 200
    _validate_openapi_schema("LatestPlanResponse", with_stale_plan.json())
    assert with_stale_plan.json()["plan"]["stale"] is True
