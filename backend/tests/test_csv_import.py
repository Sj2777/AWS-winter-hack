"""Tests for the redesign name-and-age CSV import flow."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import Settings
from app.domain.services.csv_import import parse_guests_csv
from app.errors import RequestFieldValidationError
from app.main import create_app
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"


def _client_and_event() -> tuple[TestClient, str, dict[str, str]]:
    client = TestClient(create_app(Settings(env="local", auth_mode="dev")))
    headers = {"X-Dev-User": "csv-owner"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "CSV Import"}).json()[
        "id"
    ]
    return client, event_id, headers


def test_name_age_preview_is_read_only_and_commit_requires_replace() -> None:
    client, event_id, headers = _client_and_event()
    body = {"csv": "Name,Age,Family Side,VIP Tier,Mobility Need\nAsha,34,bride,3,none\n"}
    preview = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview", headers=headers, json=body
    )
    assert preview.status_code == 200
    assert preview.json()["rows"][0]["name"] == "Asha"
    assert preview.json()["rows"][0]["familySide"] == "bride"
    assert client.get(f"/api/v1/events/{event_id}/guests", headers=headers).json() == []

    committed = client.post(f"/api/v1/events/{event_id}/guests/import", headers=headers, json=body)
    assert committed.status_code == 201
    assert committed.json()["imported"] == 1
    duplicate = client.post(f"/api/v1/events/{event_id}/guests/import", headers=headers, json=body)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "guest_import_requires_replace"
    replaced = client.post(
        f"/api/v1/events/{event_id}/guests/import",
        headers=headers,
        json={"csv": "Full Name,Age\nRavi,50\n", "replace": True},
    )
    assert replaced.status_code == 201
    guests = client.get(f"/api/v1/events/{event_id}/guests", headers=headers).json()
    assert [guest["name"] for guest in guests] == ["Ravi"]


def test_age_defaults_duplicate_warnings_and_missing_name_header() -> None:
    parsed = parse_guests_csv("Name,Age\nAsha,\nAsha,\n")
    assert [row.age for row in parsed.rows] == [35, 35]
    assert [(warning.row, warning.column) for warning in parsed.warnings] == [
        (2, "age"),
        (3, "age"),
        (3, "name"),
    ]
    client, event_id, headers = _client_and_event()
    missing = client.post(
        f"/api/v1/events/{event_id}/guests/import-preview",
        headers=headers,
        json={"csv": "Age,Family\n34,Sharma\n"},
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "file_name",
    ["sample_event_4_guests.csv", "sample_guests_400.csv", "sample_guests_edge_cases.csv"],
)
def test_existing_extended_samples_still_import(file_name: str) -> None:
    raw = (DATA_DIR / file_name).read_bytes().decode("utf-8-sig")
    preview = parse_guests_csv(raw)
    assert preview.errors == []
    assert preview.rows


def test_invalid_rows_and_limits() -> None:
    invalid = parse_guests_csv("Name,Age,VIP Tier\n,30,0\nAsha,121,0\nRavi,30,9\n")
    assert [issue.column for issue in invalid.errors] == ["name", "age", "vip tier"]
    with pytest.raises(RequestFieldValidationError):
        parse_guests_csv("no name header\n")
    too_many = "Name,Age\n" + "Asha,30\n" * 1001
    with pytest.raises(RequestFieldValidationError):
        parse_guests_csv(too_many)
