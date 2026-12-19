"""Tests for BE-7 Step 2 guests endpoint (PUT /events/{id}/guests)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import jsonschema
import pytest
import yaml
from app.config import Settings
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

    table_name = "shaadi-guests-test-events"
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


def _valid_guests_payload() -> dict[str, Any]:
    return {
        "families": [
            {
                "id": "f_a1b2c3",
                "name": "शर्मा परिवार",
                "members": [
                    {
                        "id": "m_a1b2c3",
                        "name": "रमेश शर्मा",
                        "age": 72,
                        "uncertain": True,
                        "wheelchair": False,
                    },
                    {
                        "id": "m_d4e5f6",
                        "name": "Anita Sharma",
                        "age": 68,
                        "uncertain": False,
                        "wheelchair": True,
                    },
                ],
            },
            {
                "id": "f_g7h8i9",
                "name": "Verma",
                "members": [
                    {
                        "id": "m_g7h8i9",
                        "name": "Deepak Verma",
                        "age": 38,
                        "uncertain": False,
                        "wheelchair": False,
                    }
                ],
            },
        ],
        "constraints": [
            {
                "id": "c_j1k2l3",
                "type": "keep_apart",
                "memberIds": ["m_a1b2c3", "m_g7h8i9"],
            }
        ],
    }


def test_guests_save_reload_summary_and_setup_preservation(
    client_and_app: tuple[TestClient, Any],
) -> None:
    client, _ = client_and_app
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post(
        "/api/v1/events",
        headers=headers,
        json={"name": "Guests Wedding", "date": "2027-01-24"},
    ).json()["id"]

    # First save setup (revision 0 -> 1)
    setup_payload = {
        "settings": {"expectedGuests": 3, "defaultSeatsPerTable": 10},
        "tables": [{"id": "t_111111", "label": "Table 1", "seats": 10, "tags": ["warm"]}],
    }
    r_setup = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "0"},
        json=setup_payload,
    )
    assert r_setup.status_code == 200

    # Save guests (revision 1 -> 2), setup survives
    guests_payload = _valid_guests_payload()
    r_guests = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "1"},
        json=guests_payload,
    )
    assert r_guests.status_code == 200
    body = r_guests.json()
    _validate_openapi_schema("Event", body)
    assert body["revision"] == 2
    assert body["families"] == guests_payload["families"]
    assert body["constraints"] == guests_payload["constraints"]
    assert body["tables"] == setup_payload["tables"]
    assert body["settings"] == {
        **setup_payload["settings"],
        "bufferSeats": 0,
        "sponsorLimit": 2,
        "maxClusterSize": 12,
        "deadline": None,
        "phase": "draft",
    }

    # Reload and summary memberCount
    reloaded = client.get(f"/api/v1/events/{event_id}", headers=headers)
    assert reloaded.status_code == 200
    assert reloaded.json() == body

    summaries = client.get("/api/v1/events", headers=headers).json()
    assert summaries[0]["memberCount"] == 3
    assert summaries[0]["tableCount"] == 1

    # Later setup save (revision 2 -> 3) preserves guests
    r_setup2 = client.put(
        f"/api/v1/events/{event_id}/setup",
        headers={**headers, "If-Match": "2"},
        json={
            "settings": {"expectedGuests": 4, "defaultSeatsPerTable": 8},
            "tables": [{"id": "t_111111", "label": "Table 1", "seats": 8, "tags": []}],
        },
    )
    assert r_setup2.status_code == 200
    assert r_setup2.json()["revision"] == 3
    assert r_setup2.json()["families"] == guests_payload["families"]
    assert r_setup2.json()["constraints"] == guests_payload["constraints"]


def test_guests_if_match_and_non_owner(client_and_app: tuple[TestClient, Any]) -> None:
    client, _ = client_and_app
    headers_a = {"X-Dev-User": "user-a"}
    headers_b = {"X-Dev-User": "user-b"}
    event_id = client.post("/api/v1/events", headers=headers_a, json={"name": "Own"}).json()["id"]
    payload = _valid_guests_payload()

    # Non-owner and missing -> 404 before revision check
    for target in (event_id, "e_missing1"):
        for extra in ({}, {"If-Match": "99"}):
            resp = client.put(
                f"/api/v1/events/{target}/guests",
                headers={**headers_b, **extra},
                json=payload,
            )
            assert resp.status_code == 404
            _validate_openapi_schema("ErrorResponse", resp.json())

    # Missing If-Match -> 428
    missing = client.put(f"/api/v1/events/{event_id}/guests", headers=headers_a, json=payload)
    assert missing.status_code == 428
    assert missing.json()["error"]["code"] == "precondition_required"

    # Malformed If-Match -> 422
    bad = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers_a, "If-Match": "bad"},
        json=payload,
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"

    # Stale If-Match -> 409
    assert (
        client.put(
            f"/api/v1/events/{event_id}/guests",
            headers={**headers_a, "If-Match": "0"},
            json=payload,
        ).status_code
        == 200
    )
    stale = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers_a, "If-Match": "0"},
        json=payload,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "revision_conflict"
    assert stale.json()["error"]["details"] == {"currentRevision": 1}


def test_guests_boundaries_and_1000_members_and_oversize(
    client_and_app: tuple[TestClient, Any],
) -> None:
    client, _ = client_and_app
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Scale"}).json()["id"]

    # Realistic 1,000 members (40 families x 25 members) saves cleanly
    families_1000 = [
        {
            "id": f"f_{f:06d}",
            "name": f"Family {f}",
            "members": [
                {
                    "id": f"m_{f * 25 + m:06d}",
                    "name": f"Guest {f * 25 + m}",
                    "age": 0 if (f + m) % 2 == 0 else 120,
                    "uncertain": False,
                    "wheelchair": False,
                }
                for m in range(25)
            ],
        }
        for f in range(40)
    ]
    ok_1000 = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "0"},
        json={"families": families_1000, "constraints": []},
    )
    assert ok_1000.status_code == 200
    assert ok_1000.json()["revision"] == 1

    # 1,001 members -> 409 limit_exceeded
    families_1001 = [
        *families_1000,
        {
            "id": "f_extra01",
            "name": "Extra",
            "members": [
                {
                    "id": "m_extra01",
                    "name": "Extra Guest",
                    "age": 30,
                    "uncertain": False,
                    "wheelchair": False,
                }
            ],
        },
    ]
    over_1000 = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "1"},
        json={"families": families_1001, "constraints": []},
    )
    assert over_1000.status_code == 409
    _validate_openapi_schema("ErrorResponse", over_1000.json())
    assert over_1000.json()["error"]["code"] == "limit_exceeded"
    assert over_1000.json()["error"]["details"] == {
        "limit": "members_per_event",
        "max": 1000,
        "actual": 1001,
    }

    # Oversize item (>400 KB: 1,000 families x 80-char Devanagari names) -> 409 limit_exceeded
    name_80 = "अ" * 80
    oversize_families = [
        {
            "id": f"f_{i:06d}",
            "name": name_80,
            "members": [
                {
                    "id": f"m_{i:06d}",
                    "name": name_80,
                    "age": 45,
                    "uncertain": True,
                    "wheelchair": True,
                }
            ],
        }
        for i in range(1000)
    ]
    over_bytes = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "1"},
        json={"families": oversize_families, "constraints": []},
    )
    assert over_bytes.status_code == 409
    _validate_openapi_schema("ErrorResponse", over_bytes.json())
    assert over_bytes.json()["error"]["code"] == "limit_exceeded"
    assert over_bytes.json()["error"]["details"]["limit"] == "event_item_bytes"


def test_guests_validation_and_no_pii_in_errors_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(Settings(env="local", auth_mode="dev"))
    client = TestClient(app)
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Val"}).json()["id"]

    secret_name = "SensitivePersonNameXYZ"
    secret_age = 999

    def member(mid: str, name: str = "Valid", age: int = 30) -> dict[str, Any]:
        return {"id": mid, "name": name, "age": age, "uncertain": False, "wheelchair": False}

    # 30 members in one family passes
    ok_30 = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "0"},
        json={
            "families": [
                {
                    "id": "f_111111",
                    "name": "A" * 80,
                    "members": [member(f"m_{i:06d}", name="B" * 80) for i in range(30)],
                }
            ],
            "constraints": [],
        },
    )
    assert ok_30.status_code == 200

    invalid_cases = [
        # 31 members in one family
        {
            "families": [
                {
                    "id": "f_111111",
                    "name": "Fam",
                    "members": [member(f"m_{i:06d}") for i in range(31)],
                }
            ],
            "constraints": [],
        },
        # age -1 and 999 (PII check)
        {
            "families": [
                {
                    "id": "f_111111",
                    "name": secret_name,
                    "members": [member("m_111111", name=secret_name, age=-1)],
                }
            ],
            "constraints": [],
        },
        {
            "families": [
                {
                    "id": "f_111111",
                    "name": "Fam",
                    "members": [member("m_111111", name=secret_name, age=secret_age)],
                }
            ],
            "constraints": [],
        },
        # name empty and >80
        {
            "families": [{"id": "f_111111", "name": "", "members": []}],
            "constraints": [],
        },
        {
            "families": [
                {"id": "f_111111", "name": "Fam", "members": [member("m_111111", name="X" * 81)]}
            ],
            "constraints": [],
        },
        # duplicate family ID
        {
            "families": [
                {"id": "f_111111", "name": "F1", "members": []},
                {"id": "f_111111", "name": "F2", "members": []},
            ],
            "constraints": [],
        },
        # duplicate member ID across different families
        {
            "families": [
                {"id": "f_111111", "name": "F1", "members": [member("m_111111")]},
                {"id": "f_222222", "name": "F2", "members": [member("m_111111")]},
            ],
            "constraints": [],
        },
        # duplicate constraint ID
        {
            "families": [
                {
                    "id": "f_111111",
                    "name": "F1",
                    "members": [member("m_111111"), member("m_222222")],
                }
            ],
            "constraints": [
                {"id": "c_111111", "type": "keep_apart", "memberIds": ["m_111111", "m_222222"]},
                {"id": "c_111111", "type": "keep_apart", "memberIds": ["m_111111", "m_222222"]},
            ],
        },
        # dangling constraint reference
        {
            "families": [{"id": "f_111111", "name": "F1", "members": [member("m_111111")]}],
            "constraints": [
                {"id": "c_111111", "type": "keep_apart", "memberIds": ["m_111111", "m_missing1"]}
            ],
        },
        # duplicated member ID within same constraint
        {
            "families": [{"id": "f_111111", "name": "F1", "members": [member("m_111111")]}],
            "constraints": [
                {"id": "c_111111", "type": "keep_apart", "memberIds": ["m_111111", "m_111111"]}
            ],
        },
    ]

    with caplog.at_level(logging.DEBUG):
        for payload in invalid_cases:
            resp = client.put(
                f"/api/v1/events/{event_id}/guests",
                headers={**headers, "If-Match": "1"},
                json=payload,
            )
            assert resp.status_code == 422
            _validate_openapi_schema("ErrorResponse", resp.json())
            assert resp.json()["error"]["code"] == "validation_error"
            assert secret_name not in resp.text
            assert str(secret_age) not in resp.text

    assert secret_name not in caplog.text
    assert str(secret_age) not in caplog.text
