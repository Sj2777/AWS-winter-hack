"""Tests for BE-8 CSV import preview (POST /events/{id}/guests/import-preview)."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi.yaml"
_OPENAPI_SPEC: dict[str, Any] = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))


def _validate_openapi_schema(schema_name: str, payload: Any) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$ref": f"#/components/schemas/{schema_name}",
        "components": _OPENAPI_SPEC["components"],
    }
    jsonschema.validate(instance=payload, schema=schema)


def _make_client_and_event() -> tuple[TestClient, str, dict[str, str]]:
    app = create_app(Settings(env="local", auth_mode="dev"))
    client = TestClient(app)
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "CSV Test"}).json()[
        "id"
    ]
    return client, event_id, headers


def test_import_preview_auth_ownership_and_no_mutation() -> None:
    client, event_id, headers_a = _make_client_and_event()
    headers_b = {"X-Dev-User": "user-b"}
    csv_body = {"csv": "family,name,age,uncertain\nSharma,Ramesh Sharma,72,yes\n"}

    # No auth -> 401
    unauth = client.post(f"/api/v1/events/{event_id}/guests/import-preview", json=csv_body)
    assert unauth.status_code == 401
    _validate_openapi_schema("ErrorResponse", unauth.json())

    # Non-owner & missing -> 404
    for target in (event_id, "e_missing1"):
        resp = client.post(
            f"/api/v1/events/{target}/guests/import-preview",
            headers=headers_b,
            json=csv_body,
        )
        assert resp.status_code == 404
        _validate_openapi_schema("ErrorResponse", resp.json())

    # Owner preview succeeds and does NOT mutate stored event
    ok = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers_a,
        json=csv_body,
    )
    assert ok.status_code == 200
    _validate_openapi_schema("ImportPreviewResponse", ok.json())
    assert len(ok.json()["families"]) == 1

    stored = client.get(f"/api/v1/events/{event_id}", headers=headers_a).json()
    assert stored["revision"] == 0
    assert stored["families"] == []


@pytest.mark.parametrize(
    ("raw_val", "expected"),
    [
        ("yes", True),
        ("YES", True),
        ("true", True),
        ("True", True),
        ("y", True),
        ("1", True),
        ("no", False),
        ("false", False),
        ("n", False),
        ("0", False),
        ("", False),
        ("  ", False),
    ],
)
def test_boolean_variants_and_optional_wheelchair(raw_val: str, expected: bool) -> None:
    client, event_id, headers = _make_client_and_event()
    # Omit wheelchair column entirely
    csv_text = f"FAMILY,Name,AGE,Uncertain\nSharma,Ramesh Sharma,72,{raw_val}\n"
    resp = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": csv_text},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["errors"] == []
    member = data["families"][0]["members"][0]
    assert member["uncertain"] is expected
    assert member["wheelchair"] is False


def test_bom_crlf_quoted_blank_family_and_case_grouping() -> None:
    client, event_id, headers = _make_client_and_event()
    csv_text = (
        "\ufeffFamily,name,age,uncertain,wheelchair\r\n"
        '"  Sharma, North  ","Ramesh, Jr.",72,yes,no\r\n'
        '"sharma, north",Anita Sharma,68,no,yes\r\n'
        ",Solo Guest,29,no,no\r\n"
    )
    resp = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": csv_text},
    )
    assert resp.status_code == 200
    data = resp.json()
    _validate_openapi_schema("ImportPreviewResponse", data)
    assert data["errors"] == []
    assert data["warnings"] == []
    assert len(data["families"]) == 2
    assert data["families"][0]["name"] == "Sharma, North"
    assert len(data["families"][0]["members"]) == 2
    assert data["families"][1]["name"] == "Solo Guest"
    assert len(data["families"][1]["members"]) == 1


@pytest.mark.parametrize(
    ("csv_text", "expected_col"),
    [
        ("family,name,age,uncertain\nSharma,,72,no\n", "name"),
        ("family,name,age,uncertain\nSharma,Ramesh,,no\n", "age"),
        ("family,name,age,uncertain\nSharma,Ramesh,abc,no\n", "age"),
        ("family,name,age,uncertain\nSharma,Ramesh,-1,no\n", "age"),
        ("family,name,age,uncertain\nSharma,Ramesh,121,no\n", "age"),
        ("family,name,age,uncertain\nSharma,Ramesh,72,maybe\n", "uncertain"),
        ("family,name,age,uncertain,wheelchair\nSharma,Ramesh,72,no,dunno\n", "wheelchair"),
        (f"family,name,age,uncertain\nSharma,{'X' * 81},72,no\n", "name"),
        (f"family,name,age,uncertain\n{'F' * 81},Ramesh,72,no\n", "family"),
    ],
)
def test_row_level_errors_report_column_and_row(csv_text: str, expected_col: str) -> None:
    client, event_id, headers = _make_client_and_event()
    resp = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": csv_text},
    )
    assert resp.status_code == 200
    data = resp.json()
    _validate_openapi_schema("ImportPreviewResponse", data)
    assert data["families"] == []
    assert len(data["errors"]) == 1
    assert data["errors"][0]["row"] == 2
    assert data["errors"][0]["column"] == expected_col


def test_file_level_errors_and_1mb_byte_limit() -> None:
    client, event_id, headers = _make_client_and_event()

    # Empty / no header -> 422
    for bad_csv in (
        "",
        "   \n  ",
        "family,name,age\nSharma,Ramesh,72\n",  # missing uncertain
        'family,name,age,uncertain\n"a"b,Ramesh,72,no\n',  # malformed quoting
        'family,name,age,uncertain\n"unclosed,Ramesh,72,no\nVerma,Deepak,38,no\n',  # unclosed quote
    ):
        resp = client.post(
            f"/api/v1/events/{event_id}/guests/import-preview",
            headers=headers,
            json={"csv": bad_csv},
        )
        assert resp.status_code == 422
        _validate_openapi_schema("ErrorResponse", resp.json())
        assert resp.json()["error"]["code"] == "validation_error"

    # > 1 MB in UTF-8 bytes (even if < 1M chars using 3-byte Devanagari) -> 413 payload_too_large
    big_csv = "family,name,age,uncertain\n" + ("अ,ब,30,no\n" * 90000)
    assert len(big_csv) < 1_048_576
    assert len(big_csv.encode("utf-8")) > 1_048_576
    too_big = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": big_csv},
    )
    assert too_big.status_code == 413
    _validate_openapi_schema("ErrorResponse", too_big.json())
    assert too_big.json()["error"]["code"] == "payload_too_large"
    assert too_big.json()["error"]["details"] == {}


def test_over_1000_members_keeps_first_1000_and_errors_on_extra() -> None:
    client, event_id, headers = _make_client_and_event()
    rows = ["family,name,age,uncertain"]
    for i in range(1002):
        rows.append(f"Fam {i // 25},Guest {i},30,no")

    resp = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": "\n".join(rows) + "\n"},
    )
    assert resp.status_code == 200
    data = resp.json()
    _validate_openapi_schema("ImportPreviewResponse", data)
    total_members = sum(len(f["members"]) for f in data["families"])
    assert total_members == 1000
    assert [e["row"] for e in data["errors"]] == [1002, 1003]


def test_data_files_and_save_400_through_put_guests(caplog: pytest.LogCaptureFixture) -> None:
    client, event_id, headers = _make_client_and_event()

    # 1. sample_guests_400.csv: < 1s, 0 errors/warnings, saves cleanly via PUT /guests
    csv_400 = (DATA_DIR / "sample_guests_400.csv").read_text(encoding="utf-8")
    with caplog.at_level(logging.DEBUG):
        t0 = time.perf_counter()
        r_400 = client.post(
            f"/api/v1/events/{event_id}/guests/import-preview",
            headers=headers,
            json={"csv": csv_400},
        )
        elapsed = time.perf_counter() - t0
    assert elapsed < 0.5
    assert r_400.status_code == 200
    d_400 = r_400.json()
    _validate_openapi_schema("ImportPreviewResponse", d_400)
    assert d_400["errors"] == []
    assert d_400["warnings"] == []
    assert len(d_400["families"]) == 120
    assert sum(len(f["members"]) for f in d_400["families"]) == 398
    assert "रमेश" not in caplog.text

    r_save = client.put(
        f"/api/v1/events/{event_id}/guests",
        headers={**headers, "If-Match": "0"},
        json={"families": d_400["families"], "constraints": []},
    )
    assert r_save.status_code == 200
    assert r_save.json()["revision"] == 1

    # 2. sample_guests_edge_cases.csv: BOM + CRLF + mixed-case + booleans + blank family
    csv_edge = (DATA_DIR / "sample_guests_edge_cases.csv").read_bytes().decode("utf-8")
    r_edge = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": csv_edge},
    )
    assert r_edge.status_code == 200
    d_edge = r_edge.json()
    _validate_openapi_schema("ImportPreviewResponse", d_edge)
    assert d_edge["errors"] == []
    assert d_edge["warnings"] == []
    assert [f["name"] for f in d_edge["families"]] == [
        "Sharma, South Delhi",
        "verma",
        "Kapoor",
        "Solo Guest",
        "Patel",
    ]
    assert len(d_edge["families"][1]["members"]) == 3

    # 3. sample_guests_errors.csv: matches data/README.md row-by-row
    csv_err = (DATA_DIR / "sample_guests_errors.csv").read_text(encoding="utf-8")
    r_err = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": csv_err},
    )
    assert r_err.status_code == 200
    d_err = r_err.json()
    _validate_openapi_schema("ImportPreviewResponse", d_err)
    assert [(w["row"], w["column"]) for w in d_err["warnings"]] == [(3, "name")]
    assert [(e["row"], e["column"]) for e in d_err["errors"]] == [
        (4, "name"),
        (5, "age"),
        (6, "age"),
        (7, "age"),
        (8, "uncertain"),
        (9, "wheelchair"),
        (10, "name"),
        (11, "family"),
        (42, "family"),
    ]
    bhatia = next(f for f in d_err["families"] if f["name"] == "Bhatia")
    assert len(bhatia["members"]) == 30


def test_import_preview_sample_event_4_and_extended_with_title_rows() -> None:
    client, event_id, headers = _make_client_and_event()

    # 1. sample_event_4_guests.csv through the preview endpoint
    csv_s4 = (DATA_DIR / "sample_event_4_guests.csv").read_text(encoding="utf-8")
    r_s4 = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": csv_s4},
    )
    assert r_s4.status_code == 200
    d_s4 = r_s4.json()
    _validate_openapi_schema("ImportPreviewResponse", d_s4)
    assert d_s4["errors"] == []
    assert len(d_s4["families"]) == 13
    assert sum(len(f["members"]) for f in d_s4["families"]) == 250
    assert all(len(f["members"]) <= 30 for f in d_s4["families"])

    # 2. Extended Excel-style CSV with 2 title rows above the header
    extended_with_titles = (
        "Shaadi Guest List,,,,\n"
        "Exported from Excel,,,,\n"
        "Full Name,Family Side,Age Group,RSVP Status,Mobility Need\n"
        "Ramesh Sharma,bride,senior,confirmed,none\n"
        "Anita Sharma,bride,adult,uncertain,wheelchair\n"
    )
    r_ext = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": extended_with_titles},
    )
    assert r_ext.status_code == 200
    d_ext = r_ext.json()
    _validate_openapi_schema("ImportPreviewResponse", d_ext)
    assert d_ext["errors"] == []
    assert len(d_ext["families"]) == 1
    assert d_ext["families"][0]["name"] == "Bride · Core"
    assert [m["age"] for m in d_ext["families"][0]["members"]] == [70, 40]
    assert [m["uncertain"] for m in d_ext["families"][0]["members"]] == [False, True]
    assert [m["wheelchair"] for m in d_ext["families"][0]["members"]] == [False, True]
