"""Tests for BE-5 event CRUD, dashboard list, ownership, and OpenAPI conformance."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import boto3
import jsonschema
import pytest
import yaml
from app.config import Settings
from app.domain.models import MAX_EVENTS_PER_USER, Blueprint
from app.domain.services import events as event_service
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient
from moto import mock_aws

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
_OPENAPI_SPEC: dict[str, Any] = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))


def _validate_openapi_schema(schema_name: str, payload: Any) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$ref": f"#/components/schemas/{schema_name}",
        "components": _OPENAPI_SPEC["components"],
    }
    jsonschema.validate(instance=payload, schema=schema)


def _validate_event_list(payload: Any) -> None:
    assert isinstance(payload, list)
    for item in payload:
        _validate_openapi_schema("EventSummary", item)


def _make_dev_client() -> TestClient:
    app = create_app(Settings(env="local", auth_mode="dev"))
    return TestClient(app)


def test_events_require_auth() -> None:
    client = _make_dev_client()
    for method, path, kwargs in (
        ("GET", "/api/v1/events", {}),
        ("POST", "/api/v1/events", {"json": {"name": "Wedding"}}),
        ("GET", "/api/v1/events/e_123456", {}),
        ("PATCH", "/api/v1/events/e_123456", {"json": {"name": "New"}}),
        ("DELETE", "/api/v1/events/e_123456", {}),
    ):
        resp = client.request(method, path, **kwargs)
        assert resp.status_code == 401
        _validate_openapi_schema("ErrorResponse", resp.json())
        assert resp.json()["error"]["code"] == "unauthorized"


def test_events_crud_and_openapi_validation() -> None:
    client = _make_dev_client()
    headers = {"X-Dev-User": "user-a"}

    # Initially empty
    list_empty = client.get("/api/v1/events", headers=headers)
    assert list_empty.status_code == 200
    assert list_empty.json() == []

    # Create event
    create_resp = client.post(
        "/api/v1/events",
        headers=headers,
        json={"name": "Sharma–Verma Wedding", "date": "2027-01-24"},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    _validate_openapi_schema("Event", created)
    assert created["revision"] == 0
    assert created["settings"] == {
        "expectedGuests": None,
        "defaultSeatsPerTable": 10,
        "bufferSeats": 0,
        "sponsorLimit": 2,
        "maxClusterSize": 12,
        "deadline": None,
        "phase": "draft",
    }
    assert created["tables"] == []
    assert created["families"] == []
    assert created["constraints"] == []
    assert created["blueprint"] is None
    event_id = created["id"]

    # List returns summary
    list_resp = client.get("/api/v1/events", headers=headers)
    assert list_resp.status_code == 200
    _validate_event_list(list_resp.json())
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["id"] == event_id
    assert list_resp.json()[0]["memberCount"] == 0
    assert list_resp.json()[0]["tableCount"] == 0

    # Get returns full event
    get_resp = client.get(f"/api/v1/events/{event_id}", headers=headers)
    assert get_resp.status_code == 200
    _validate_openapi_schema("Event", get_resp.json())
    assert get_resp.json() == created

    # PATCH name only: leaves date & revision unchanged
    patch_name = client.patch(
        f"/api/v1/events/{event_id}",
        headers=headers,
        json={"name": "Updated Wedding"},
    )
    assert patch_name.status_code == 200
    patched1 = patch_name.json()
    _validate_openapi_schema("Event", patched1)
    assert patched1["name"] == "Updated Wedding"
    assert patched1["date"] == "2027-01-24"
    assert patched1["revision"] == 0
    assert patched1["settings"] == created["settings"]

    # PATCH date to null: clears date, leaves name & revision unchanged
    patch_clear_date = client.patch(
        f"/api/v1/events/{event_id}",
        headers=headers,
        json={"date": None},
    )
    assert patch_clear_date.status_code == 200
    patched2 = patch_clear_date.json()
    _validate_openapi_schema("Event", patched2)
    assert patched2["name"] == "Updated Wedding"
    assert patched2["date"] is None
    assert patched2["revision"] == 0

    # DELETE returns 204 and removes event
    del_resp = client.delete(f"/api/v1/events/{event_id}", headers=headers)
    assert del_resp.status_code == 204
    assert del_resp.content == b""

    after_get = client.get(f"/api/v1/events/{event_id}", headers=headers)
    assert after_get.status_code == 404
    _validate_openapi_schema("ErrorResponse", after_get.json())


def test_validation_errors_on_event_routes() -> None:
    client = _make_dev_client()
    headers = {"X-Dev-User": "user-a"}
    created = client.post("/api/v1/events", headers=headers, json={"name": "Valid"}).json()
    event_id = created["id"]

    invalid_creates = [
        {},
        {"name": ""},
        {"name": "x" * 81},
        {"name": "Valid", "date": "not-a-date"},
        {"name": "Valid", "extra": 1},
    ]
    for payload in invalid_creates:
        resp = client.post("/api/v1/events", headers=headers, json=payload)
        assert resp.status_code == 422
        _validate_openapi_schema("ErrorResponse", resp.json())
        assert resp.json()["error"]["code"] == "validation_error"

    invalid_patches = [
        {},
        {"name": None},
        {"name": ""},
        {"name": "x" * 81},
        {"date": "2027-99-99"},
        {"extra": "bad"},
    ]
    for payload in invalid_patches:
        resp = client.patch(f"/api/v1/events/{event_id}", headers=headers, json=payload)
        assert resp.status_code == 422
        _validate_openapi_schema("ErrorResponse", resp.json())
        assert resp.json()["error"]["code"] == "validation_error"

    for method, kwargs in (
        ("GET", {}),
        ("PATCH", {"json": {"name": "Ok"}}),
        ("DELETE", {}),
    ):
        resp = client.request(method, "/api/v1/events/bad_id", headers=headers, **kwargs)
        assert resp.status_code == 422
        _validate_openapi_schema("ErrorResponse", resp.json())
        assert resp.json()["error"]["code"] == "validation_error"


def test_ownership_isolation_identical_404() -> None:
    client = _make_dev_client()
    headers_a = {"X-Dev-User": "user-a"}
    headers_b = {"X-Dev-User": "user-b"}

    event_id = client.post("/api/v1/events", headers=headers_a, json={"name": "A's Event"}).json()[
        "id"
    ]

    # User B does not see User A's event in list
    assert client.get("/api/v1/events", headers=headers_b).json() == []

    # Missing event vs non-owned event produce identical 404 body
    missing_body = client.get("/api/v1/events/e_missing1", headers=headers_b).json()
    for method, kwargs in (
        ("GET", {}),
        ("PATCH", {"json": {"name": "Hacked"}}),
        ("DELETE", {}),
    ):
        resp = client.request(method, f"/api/v1/events/{event_id}", headers=headers_b, **kwargs)
        assert resp.status_code == 404
        _validate_openapi_schema("ErrorResponse", resp.json())
        assert resp.json() == missing_body

    # User A's event is untouched
    assert client.get(f"/api/v1/events/{event_id}", headers=headers_a).json()["name"] == "A's Event"


def test_25_event_limit_and_create_after_delete() -> None:
    client = _make_dev_client()
    headers = {"X-Dev-User": "user-limit"}

    created_ids = []
    for idx in range(MAX_EVENTS_PER_USER):
        resp = client.post("/api/v1/events", headers=headers, json={"name": f"Event {idx}"})
        assert resp.status_code == 201
        created_ids.append(resp.json()["id"])

    over = client.post("/api/v1/events", headers=headers, json={"name": "Event 26"})
    assert over.status_code == 409
    _validate_openapi_schema("ErrorResponse", over.json())
    assert over.json()["error"] == {
        "code": "limit_exceeded",
        "message": f"This user already has {MAX_EVENTS_PER_USER} events.",
        "details": {"limit": "events_per_user", "max": 25, "actual": 26},
    }

    assert client.delete(f"/api/v1/events/{created_ids[0]}", headers=headers).status_code == 204
    after_delete = client.post("/api/v1/events", headers=headers, json={"name": "Event 26 ok"})
    assert after_delete.status_code == 201


def test_delete_invokes_blueprint_cleanup_hook() -> None:
    repo = InMemoryEventRepository()
    created = event_service.create_event(
        repo,
        "user-a",
        event_service.CreateEventRequest(name="With Blueprint"),
    )
    bp = Blueprint(
        key=f"blueprints/{created.id}/hall.png",
        filename="hall.png",
        contentType="image/png",
    )
    repo.set_blueprint(created.id, bp, updated_at=dt.datetime.now(dt.UTC))

    deleted_blueprints: list[Blueprint] = []
    event_service.delete_event(
        repo,
        "user-a",
        created.id,
        on_delete_blueprint=deleted_blueprints.append,
    )
    assert deleted_blueprints == [bp]
    assert repo.get(created.id) is None


def test_api_flow_with_dynamodb_moto(monkeypatch: pytest.MonkeyPatch) -> None:
    table_name = "shaadi-api-moto-events"
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    with mock_aws():
        ddb = boto3.client("dynamodb", region_name="ap-south-1")
        ddb.create_table(
            TableName=table_name,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
        )

        app = create_app(Settings(env="local", auth_mode="dev", table_name=table_name))
        client = TestClient(app)
        headers = {"X-Dev-User": "user-ddb"}

        created = client.post(
            "/api/v1/events",
            headers=headers,
            json={"name": "DynamoDB Wedding", "date": "2027-02-14"},
        )
        assert created.status_code == 201
        event_id = created.json()["id"]
        _validate_openapi_schema("Event", created.json())

        listed = client.get("/api/v1/events", headers=headers)
        assert listed.status_code == 200
        _validate_event_list(listed.json())
        assert [item["id"] for item in listed.json()] == [event_id]

        patched = client.patch(
            f"/api/v1/events/{event_id}",
            headers=headers,
            json={"name": "DynamoDB Wedding Renamed"},
        )
        assert patched.status_code == 200
        assert patched.json()["revision"] == 0
        assert patched.json()["name"] == "DynamoDB Wedding Renamed"

        assert client.delete(f"/api/v1/events/{event_id}", headers=headers).status_code == 204
        assert client.get(f"/api/v1/events/{event_id}", headers=headers).status_code == 404
