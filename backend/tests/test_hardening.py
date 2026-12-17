"""Hardening tests for BE-14: error envelopes, size limits, structured logging, and infra config."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from app.config import Settings
from app.logging import JsonFormatter
from app.main import create_app
from fastapi.testclient import TestClient


def _local_settings(*, max_request_body_bytes: int = 2 * 1024 * 1024) -> Settings:
    return Settings(
        env="local",
        auth_mode="dev",
        max_request_body_bytes=max_request_body_bytes,
    )


def _assert_error_envelope(body: dict[str, object], expected_code: str) -> None:
    assert set(body.keys()) == {"error"}
    err = body["error"]
    assert isinstance(err, dict)
    assert set(err.keys()) == {"code", "message", "details"}
    assert err["code"] == expected_code
    assert isinstance(err["message"], str) and err["message"]
    assert isinstance(err["details"], dict)


def test_error_envelopes_404_405_422_413_and_500() -> None:
    app = create_app(_local_settings(max_request_body_bytes=512))

    @app.get("/api/v1/_boom")
    def boom() -> None:
        raise RuntimeError("secret-internal-stack-value")

    client = TestClient(app, raise_server_exceptions=False)

    # 404 unknown route
    r404 = client.get("/api/v1/does-not-exist")
    assert r404.status_code == 404
    _assert_error_envelope(r404.json(), "not_found")

    # 405 method not allowed
    r405 = client.delete("/api/v1/health")
    assert r405.status_code == 405
    _assert_error_envelope(r405.json(), "validation_error")

    # 422 validation error
    r422 = client.post("/api/v1/events", headers={"X-Dev-User": "usr_harden"}, json={})
    assert r422.status_code == 422
    _assert_error_envelope(r422.json(), "validation_error")
    assert "fields" in r422.json()["error"]["details"]

    # 413 oversized request body (exceeds 512 bytes)
    oversize_payload = json.dumps({"name": "x" * 1024})
    r413 = client.post(
        "/api/v1/events",
        headers={"X-Dev-User": "usr_harden", "Content-Type": "application/json"},
        content=oversize_payload,
    )
    assert r413.status_code == 413
    _assert_error_envelope(r413.json(), "payload_too_large")
    assert r413.json()["error"]["details"] == {"maxBytes": 512}

    # 413 oversized streamed/chunked body without Content-Length
    def _chunks():
        yield b'{"name":"'
        yield b"a" * 600
        yield b'"}'

    r413_chunked = client.post(
        "/api/v1/events",
        headers={"X-Dev-User": "usr_harden", "Content-Type": "application/json"},
        content=_chunks(),
    )
    assert r413_chunked.status_code == 413
    _assert_error_envelope(r413_chunked.json(), "payload_too_large")

    # 500 unhandled exception leaks no stack trace or internal message
    r500 = client.get("/api/v1/_boom")
    assert r500.status_code == 500
    _assert_error_envelope(r500.json(), "internal_error")
    assert "secret-internal-stack-value" not in r500.text
    assert "Traceback" not in r500.text


def test_structured_json_logging_has_metadata_and_no_pii_or_tokens(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(_local_settings())
    client = TestClient(app)

    created = client.post(
        "/api/v1/events",
        headers={"X-Dev-User": "usr_log_1"},
        json={"name": "Mehta Wedding"},
    )
    assert created.status_code == 201
    event_id = created.json()["id"]
    revision = created.json()["revision"]

    secret_guest_name = "Savitri Devi SensitiveName"
    secret_token = "Bearer super-secret-jwt-token-value"

    with caplog.at_level(logging.INFO, logger="shaadi.api"):
        resp = client.put(
            f"/api/v1/events/{event_id}/guests",
            headers={
                "X-Dev-User": "usr_log_1",
                "Authorization": secret_token,
                "If-Match": str(revision),
                "X-Request-Id": "req-test-123",
            },
            json={
                "families": [
                    {
                        "id": "f_log001",
                        "name": "Mehta",
                        "members": [
                            {
                                "id": "m_log001",
                                "name": secret_guest_name,
                                "age": 68,
                                "uncertain": False,
                                "wheelchair": False,
                            }
                        ],
                    }
                ],
                "constraints": [],
            },
        )
    assert resp.status_code == 200
    assert resp.headers.get("x-request-id") == "req-test-123"

    api_records = [r for r in caplog.records if r.name == "shaadi.api"]
    assert len(api_records) >= 1
    formatter = JsonFormatter()
    formatted = formatter.format(api_records[-1])
    parsed = json.loads(formatted)

    assert parsed["message"] == "request_completed"
    assert parsed["request_id"] == "req-test-123"
    assert parsed["method"] == "PUT"
    assert parsed["path"] == f"/api/v1/events/{event_id}/guests"
    assert parsed["status_code"] == 200
    assert isinstance(parsed["duration_ms"], (int, float))
    assert parsed["user_id"] == "usr_log_1"
    assert parsed["event_id"] == event_id

    # Privacy & secret guarantees
    assert secret_guest_name not in formatted
    assert "SensitiveName" not in formatted
    assert "68" not in formatted or "68" not in str(parsed.get("message", ""))
    assert secret_token not in formatted
    assert "super-secret-jwt-token-value" not in formatted


def test_startup_guard_rejects_dev_auth_outside_local() -> None:
    with pytest.raises(RuntimeError, match="AUTH_MODE=dev"):
        Settings(env="prod", auth_mode="dev", table_name="tbl", blueprints_bucket="bkt")


def test_infra_template_hardening_defaults() -> None:
    template_path = Path(__file__).resolve().parents[2] / "infra" / "template.yaml"
    raw = template_path.read_text(encoding="utf-8")

    # Deployed Lambda env must never enable dev auth, local env, or debug routes
    assert "ENV: prod" in raw
    assert "AUTH_MODE: cognito" in raw
    assert 'DEBUG_ROUTES: "false"' in raw
    assert "AUTH_MODE: dev" not in raw
    assert "ENV: local" not in raw

    # Explicit CloudWatch log group with retention policy
    assert "Type: AWS::Logs::LogGroup" in raw
    assert "RetentionInDays: 14" in raw
    assert "LogGroup: !Ref ApiFunctionLogGroup" in raw
