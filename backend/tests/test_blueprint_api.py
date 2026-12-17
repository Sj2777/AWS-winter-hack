"""Tests for BE-9 blueprint storage endpoints (in-memory fake and moto S3)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import jsonschema
import pytest
import yaml
from app.config import Settings
from app.domain.models import MAX_BLUEPRINT_BYTES
from app.main import create_app
from app.storage.memory import InMemoryBlueprintStorage
from app.storage.s3 import S3BlueprintStorage
from fastapi.testclient import TestClient
from moto import mock_aws

OPENAPI_PATH = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
_OPENAPI_SPEC: dict[str, Any] = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))

PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF"
WEBP_BYTES = b"RIFF\x00\x00\x00\x00WEBP"


def _validate_openapi_schema(schema_name: str, payload: Any) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$ref": f"#/components/schemas/{schema_name}",
        "components": _OPENAPI_SPEC["components"],
    }
    jsonschema.validate(instance=payload, schema=schema)


def _put_object(storage: Any, bucket: str | None, key: str, data: bytes, content_type: str) -> None:
    if isinstance(storage, InMemoryBlueprintStorage):
        storage.put_object(key, data, content_type=content_type)
    else:
        assert bucket is not None
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)


@pytest.fixture(params=["memory", "s3"])
def env(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Any, str | None]]:
    if request.param == "memory":
        app = create_app(Settings(env="local", auth_mode="dev"))
        yield TestClient(app), app.state.blueprint_storage, None
        return

    bucket_name = "shaadi-test-blueprints"
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    with mock_aws():
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(
            Bucket=bucket_name,
            CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
        )
        app = create_app(Settings(env="local", auth_mode="dev"))
        storage = S3BlueprintStorage(bucket_name, region_name="ap-south-1", client=s3)
        app.state.blueprint_storage = storage
        yield TestClient(app), storage, bucket_name


def test_blueprint_upload_attach_get_replace_delete_and_revision(
    env: tuple[TestClient, Any, str | None],
) -> None:
    client, storage, bucket = env
    headers = {"X-Dev-User": "user-a"}
    created = client.post("/api/v1/events", headers=headers, json={"name": "BP Test"}).json()
    event_id = created["id"]
    assert created["revision"] == 0

    # Initially GET /blueprint -> 404
    assert client.get(f"/api/v1/events/{event_id}/blueprint", headers=headers).status_code == 404

    # 1. Request presigned upload
    up_resp = client.post(
        f"/api/v1/events/{event_id}/blueprint/upload",
        headers=headers,
        json={"filename": "hall.png", "contentType": "image/png", "sizeBytes": len(PNG_BYTES)},
    )
    assert up_resp.status_code == 200
    up_data = up_resp.json()
    _validate_openapi_schema("BlueprintUploadResponse", up_data)
    key1 = up_data["key"]
    assert key1.startswith(f"blueprints/{event_id}/")

    # Simulate direct upload
    _put_object(storage, bucket, key1, PNG_BYTES, "image/png")

    # 2. Attach blueprint -> revision unchanged (still 0)
    attach_resp = client.put(
        f"/api/v1/events/{event_id}/blueprint",
        headers=headers,
        json={"key": key1, "filename": "hall.png", "contentType": "image/png"},
    )
    assert attach_resp.status_code == 200
    attached = attach_resp.json()
    _validate_openapi_schema("Event", attached)
    assert attached["revision"] == 0
    assert attached["blueprint"] == {
        "key": key1,
        "filename": "hall.png",
        "contentType": "image/png",
    }

    # 3. Signed GET URL
    get_resp = client.get(f"/api/v1/events/{event_id}/blueprint", headers=headers)
    assert get_resp.status_code == 200
    _validate_openapi_schema("BlueprintUrlResponse", get_resp.json())
    assert key1 in get_resp.json()["url"]

    # 4. Replace with JPEG -> old PNG object is deleted, revision still 0
    up2 = client.post(
        f"/api/v1/events/{event_id}/blueprint/upload",
        headers=headers,
        json={"filename": "hall.jpg", "contentType": "image/jpeg", "sizeBytes": len(JPEG_BYTES)},
    ).json()
    key2 = up2["key"]
    _put_object(storage, bucket, key2, JPEG_BYTES, "image/jpeg")

    replace_resp = client.put(
        f"/api/v1/events/{event_id}/blueprint",
        headers=headers,
        json={"key": key2, "filename": "hall.jpg", "contentType": "image/jpeg"},
    )
    assert replace_resp.status_code == 200
    assert replace_resp.json()["revision"] == 0
    assert storage.head_and_read_prefix(key1) is None
    assert storage.head_and_read_prefix(key2) is not None

    # 5. Delete blueprint -> removes object, detaches, revision still 0
    del_resp = client.delete(f"/api/v1/events/{event_id}/blueprint", headers=headers)
    assert del_resp.status_code == 204
    assert storage.head_and_read_prefix(key2) is None
    after = client.get(f"/api/v1/events/{event_id}", headers=headers).json()
    assert after["blueprint"] is None
    assert after["revision"] == 0


def test_blueprint_validation_errors_and_ownership(
    env: tuple[TestClient, Any, str | None],
) -> None:
    client, storage, bucket = env
    headers_a = {"X-Dev-User": "user-a"}
    headers_b = {"X-Dev-User": "user-b"}
    event_id = client.post("/api/v1/events", headers=headers_a, json={"name": "Sec"}).json()["id"]

    # Wrong contentType -> 422
    bad_type = client.post(
        f"/api/v1/events/{event_id}/blueprint/upload",
        headers=headers_a,
        json={"filename": "doc.pdf", "contentType": "application/pdf", "sizeBytes": 100},
    )
    assert bad_type.status_code == 422
    _validate_openapi_schema("ErrorResponse", bad_type.json())

    # Oversize upload request (> 5 MB) -> 413 payload_too_large
    too_big = client.post(
        f"/api/v1/events/{event_id}/blueprint/upload",
        headers=headers_a,
        json={
            "filename": "huge.png",
            "contentType": "image/png",
            "sizeBytes": MAX_BLUEPRINT_BYTES + 1,
        },
    )
    assert too_big.status_code == 413
    _validate_openapi_schema("ErrorResponse", too_big.json())
    assert too_big.json()["error"]["code"] == "payload_too_large"

    # Foreign key & path traversal -> 422
    for bad_key in (
        "blueprints/e_other123/hall.png",
        f"blueprints/{event_id}/../evil.png",
    ):
        resp = client.put(
            f"/api/v1/events/{event_id}/blueprint",
            headers=headers_a,
            json={"key": bad_key, "filename": "hall.png", "contentType": "image/png"},
        )
        assert resp.status_code == 422
        _validate_openapi_schema("ErrorResponse", resp.json())

    # Missing object -> 422
    missing_obj = client.put(
        f"/api/v1/events/{event_id}/blueprint",
        headers=headers_a,
        json={
            "key": f"blueprints/{event_id}/missing.png",
            "filename": "missing.png",
            "contentType": "image/png",
        },
    )
    assert missing_obj.status_code == 422

    # Mismatched file content (text/JPEG pretending to be PNG) -> 422
    bad_key = f"blueprints/{event_id}/spoof.png"
    _put_object(storage, bucket, bad_key, b"not a png at all", "image/png")
    spoof = client.put(
        f"/api/v1/events/{event_id}/blueprint",
        headers=headers_a,
        json={"key": bad_key, "filename": "spoof.png", "contentType": "image/png"},
    )
    assert spoof.status_code == 422
    assert spoof.json()["error"]["details"]["fields"][0]["path"] == "contentType"

    # Non-owner gets 404 on all 4 blueprint routes
    assert (
        client.post(
            f"/api/v1/events/{event_id}/blueprint/upload",
            headers=headers_b,
            json={"filename": "h.png", "contentType": "image/png", "sizeBytes": 10},
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/v1/events/{event_id}/blueprint",
            headers=headers_b,
            json={"key": bad_key, "filename": "h.png", "contentType": "image/png"},
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/events/{event_id}/blueprint", headers=headers_b).status_code == 404
    assert (
        client.delete(f"/api/v1/events/{event_id}/blueprint", headers=headers_b).status_code == 404
    )


def test_event_deletion_removes_all_blueprint_objects(
    env: tuple[TestClient, Any, str | None],
) -> None:
    client, storage, bucket = env
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Del"}).json()["id"]

    key = f"blueprints/{event_id}/hall.webp"
    _put_object(storage, bucket, key, WEBP_BYTES, "image/webp")
    assert (
        client.put(
            f"/api/v1/events/{event_id}/blueprint",
            headers=headers,
            json={"key": key, "filename": "hall.webp", "contentType": "image/webp"},
        ).status_code
        == 200
    )

    assert client.delete(f"/api/v1/events/{event_id}", headers=headers).status_code == 204
    assert storage.head_and_read_prefix(key) is None


def test_event_deletion_removes_unattached_blueprint_objects(
    env: tuple[TestClient, Any, str | None],
) -> None:
    client, storage, bucket = env
    headers = {"X-Dev-User": "user-a"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Unattached"}).json()[
        "id"
    ]

    key = f"blueprints/{event_id}/orphan.png"
    _put_object(storage, bucket, key, PNG_BYTES, "image/png")
    assert storage.head_and_read_prefix(key) is not None

    assert client.delete(f"/api/v1/events/{event_id}", headers=headers).status_code == 204
    assert storage.head_and_read_prefix(key) is None
