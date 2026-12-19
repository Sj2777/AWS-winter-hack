"""Tests for BE-6 Step 1 setup endpoint (PUT /events/{id}/setup)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import jsonschema
import pytest
import yaml
from app.config import Settings
from app.domain.models import Blueprint, Constraint, Family, Member
from app.main import create_app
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


@pytest.fixture(params=["memory", "dynamodb"])
def client_and_app(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Any]]:
    if request.param == "memory":
        app = create_app(Settings(env="local", auth_mode="dev"))
        yield TestClient(app), app
        return

    table_name = "shaadi-setup-test-events"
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
        yield TestClient(app), app


def _valid_setup_payload(
    *,
    x: float = 0.31,
    y: float = 0.22,
    seats: int = 10,
) -> dict[str, Any]:
    return {
        "settings": {"expectedGuests": 120, "defaultSeatsPerTable": 10},
        "tables": [
            {
                "id": "t_a1b2c3",
                "label": "Table 1",
                "seats": seats,
                "tags": ["warm"],
                "position": {"x": x, "y": y},
            },
            {
                "id": "t_d4e5f6",
                "label": "Table 2",
                "seats": 8,
                "tags": ["accessible"],
            },
        ],
    }


def test_setup_save_reload_position_bump_and_summary(
    client_and_app: tuple[TestClient, Any],
) -> None:
    client, _ = client_and_app
    headers = {"X-Dev-User": "user-a"}

    created = client.post(
        "/api/v1/events",
        headers=headers,
        json={"name": "Setup Wedding", "date": "2027-01-24"},
    ).json()
    event_id = created["id"]
    assert created["revision"] == 0

    # Save setup with If-Match: 0
    resp1 = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "0"},
        json=_valid_setup_payload(),
    )
    assert resp1.status_code == 200
    body1 = resp1.json()
    _validate_openapi_schema("Event", body1)
    assert body1["revision"] == 1
    assert len(body1["tables"]) == 2
    assert body1["settings"] == {
        "expectedGuests": 120,
        "defaultSeatsPerTable": 10,
        "bufferSeats": 0,
        "sponsorLimit": 2,
        "maxClusterSize": 12,
        "deadline": None,
        "phase": "draft",
    }

    # Reload returns identical data, summary tableCount is 2
    reloaded = client.get(f"/api/v1/events/{event_id}", headers=headers)
    assert reloaded.status_code == 200
    assert reloaded.json() == body1

    summaries = client.get("/api/v1/events", headers=headers).json()
    assert summaries[0]["tableCount"] == 2

    # Position-only change also bumps revision
    resp2 = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "1"},
        json=_valid_setup_payload(x=0.5, y=0.75),
    )
    assert resp2.status_code == 200
    assert resp2.json()["revision"] == 2
    assert resp2.json()["tables"][0]["position"] == {"x": 0.5, "y": 0.75}


def test_two_saves_same_revision_second_conflicts_without_mutating(
    client_and_app: tuple[TestClient, Any],
) -> None:
    client, _ = client_and_app
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Race"}).json()["id"]

    first = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "0"},
        json=_valid_setup_payload(seats=10),
    )
    assert first.status_code == 200

    second = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "0"},
        json=_valid_setup_payload(seats=20),
    )
    assert second.status_code == 409
    _validate_openapi_schema("ErrorResponse", second.json())
    assert second.json()["error"]["code"] == "revision_conflict"
    assert second.json()["error"]["details"] == {"currentRevision": 1}

    after = client.get(f"/api/v1/events/{event_id}", headers=headers).json()
    assert after["revision"] == 1
    assert after["tables"][0]["seats"] == 10


def test_missing_and_malformed_if_match(client_and_app: tuple[TestClient, Any]) -> None:
    client, _ = client_and_app
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Headers"}).json()["id"]

    missing = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers=headers,
        json=_valid_setup_payload(),
    )
    assert missing.status_code == 428
    _validate_openapi_schema("ErrorResponse", missing.json())
    assert missing.json()["error"]["code"] == "precondition_required"

    for bad_if_match in ("", "abc", "-1", '"0"', "1.0", " 0"):
        malformed = client.put(
            f"/api/v1/events/{event_id}/setup",
            headers={**headers, "If-Match": bad_if_match},
            json=_valid_setup_payload(),
        )
        assert malformed.status_code == 422
        _validate_openapi_schema("ErrorResponse", malformed.json())
        assert malformed.json()["error"]["code"] == "validation_error"
        assert malformed.json()["error"]["details"]["fields"][0]["path"] == "If-Match"


def test_non_owner_and_missing_event_return_404_before_revision_check(
    client_and_app: tuple[TestClient, Any],
) -> None:
    client, _ = client_and_app
    headers_a = {"X-Dev-User": "user-a"}
    headers_b = {"X-Dev-User": "user-b"}
    event_id = client.post("/api/v1/events", headers=headers_a, json={"name": "Private"}).json()[
        "id"
    ]

    # Even without If-Match or with stale If-Match, non-owner and missing get 404
    for target_id in (event_id, "e_missing1"):
        for extra_headers in ({}, {"If-Match": "99"}):
            resp = client.put(
                f"/api/v1/events/{target_id}/setup",
                headers={**headers_b, **extra_headers},
                json=_valid_setup_payload(),
            )
            assert resp.status_code == 404
            _validate_openapi_schema("ErrorResponse", resp.json())
            assert resp.json()["error"]["code"] == "not_found"


def test_guests_constraints_blueprint_and_metadata_survive_setup_save(
    client_and_app: tuple[TestClient, Any],
) -> None:
    client, app = client_and_app
    headers = {"X-Dev-User": "user-a"}
    created = client.post(
        "/api/v1/events",
        headers=headers,
        json={"name": "Keep Guests", "date": "2027-03-01"},
    ).json()
    event_id = created["id"]

    # Seed families, constraints, and blueprint directly in repo
    repo = app.state.event_repo
    stored = repo.get(event_id)
    assert stored is not None
    bp = Blueprint(
        key=f"blueprints/{event_id}/hall.png", filename="hall.png", contentType="image/png"
    )
    seeded = stored.event.model_copy(
        update={
            "families": [
                Family(
                    id="f_111111",
                    name="Sharma",
                    members=[
                        Member(
                            id="m_111111", name="Ramesh", age=70, uncertain=False, wheelchair=False
                        ),
                        Member(
                            id="m_222222", name="Suresh", age=40, uncertain=False, wheelchair=False
                        ),
                    ],
                )
            ],
            "constraints": [
                Constraint(id="c_111111", type="keep_apart", memberIds=["m_111111", "m_222222"])
            ],
        }
    )
    saved_inputs = repo.save_inputs(seeded, expected_revision=0)
    assert saved_inputs.revision == 1
    repo.set_blueprint(event_id, bp, updated_at=dt.datetime.now(dt.UTC))

    # Now save setup at revision 1
    resp = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "1"},
        json=_valid_setup_payload(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["revision"] == 2
    assert body["name"] == "Keep Guests"
    assert body["date"] == "2027-03-01"
    assert body["blueprint"] == bp.model_dump(mode="json", by_alias=True)
    assert len(body["families"]) == 1
    assert len(body["families"][0]["members"]) == 2
    assert len(body["constraints"]) == 1


def test_setup_validation_boundaries() -> None:
    app = create_app(Settings(env="local", auth_mode="dev"))
    client = TestClient(app)
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Bounds"}).json()["id"]

    # Valid boundaries: 300 tables, seats=1 and 30, label=1 and 40, tags=["warm","accessible"],
    # position=(0.0, 1.0), expectedGuests=0 and 5000, defaultSeatsPerTable=1 and 30
    tables_300 = [
        {
            "id": f"t_{i:06d}",
            "label": "A" * (40 if i == 0 else 1),
            "seats": 1 if i % 2 == 0 else 30,
            "tags": ["warm", "accessible"] if i == 0 else [],
            "position": {"x": 0.0, "y": 1.0},
        }
        for i in range(300)
    ]
    ok_resp = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "0"},
        json={
            "settings": {"expectedGuests": 5000, "defaultSeatsPerTable": 30},
            "tables": tables_300,
        },
    )
    assert ok_resp.status_code == 200

    # Invalid cases
    def make_table(**overrides: Any) -> dict[str, Any]:
        base: dict[str, Any] = {"id": "t_111111", "label": "Table 1", "seats": 10, "tags": []}
        base.update(overrides)
        return base

    invalid_payloads = [
        # 301 tables
        {
            "settings": {"expectedGuests": 0, "defaultSeatsPerTable": 1},
            "tables": [make_table(id=f"t_{i:06d}") for i in range(301)],
        },
        # duplicate table IDs
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(id="t_111111"), make_table(id="t_111111")],
        },
        # bad table ID pattern
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(id="x_111111")],
        },
        # seats 0 and 31
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(seats=0)],
        },
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(seats=31)],
        },
        # label empty and >40
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(label="")],
        },
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(label="A" * 41)],
        },
        # duplicate tags and unknown tag
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(tags=["warm", "warm"])],
        },
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(tags=["vip"])],
        },
        # position out of 0..1
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(position={"x": -0.01, "y": 0.5})],
        },
        {
            "settings": {"expectedGuests": None, "defaultSeatsPerTable": 10},
            "tables": [make_table(position={"x": 0.5, "y": 1.01})],
        },
        # settings out of range
        {"settings": {"expectedGuests": -1, "defaultSeatsPerTable": 10}, "tables": []},
        {"settings": {"expectedGuests": 5001, "defaultSeatsPerTable": 10}, "tables": []},
        {"settings": {"expectedGuests": None, "defaultSeatsPerTable": 0}, "tables": []},
        {"settings": {"expectedGuests": None, "defaultSeatsPerTable": 31}, "tables": []},
    ]

    for payload in invalid_payloads:
        bad = client.put(
            f"/api/v1/events/{event_id}/setup",
            headers={**headers, "If-Match": "1"},
            json=payload,
        )
        assert bad.status_code == 422
        _validate_openapi_schema("ErrorResponse", bad.json())
        assert bad.json()["error"]["code"] == "validation_error"
        assert len(bad.json()["error"]["details"]["fields"]) >= 1
