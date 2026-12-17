"""Tests for error envelope handling across all error types."""

from __future__ import annotations

from app.config import Settings
from app.errors import (
    LimitExceededError,
    NotFoundError,
    PayloadTooLargeError,
    PlanGenerationUnavailableError,
    PreconditionRequiredError,
    RevisionConflictError,
    UnauthorizedError,
)
from app.main import create_app
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field


class _DummyBody(BaseModel):
    count: int = Field(ge=1)


def _make_test_client() -> TestClient:
    app = create_app(Settings(env="local", auth_mode="dev"))
    router = APIRouter()

    @router.post("/_test/validate")
    def _validate(body: _DummyBody) -> dict[str, int]:
        return {"count": body.count}

    @router.get("/_test/unauthorized")
    def _unauthorized() -> None:
        raise UnauthorizedError()

    @router.get("/_test/not-found")
    def _not_found() -> None:
        raise NotFoundError("Event not found.")

    @router.get("/_test/revision-conflict")
    def _revision_conflict() -> None:
        raise RevisionConflictError(current_revision=5)

    @router.get("/_test/limit-exceeded")
    def _limit_exceeded() -> None:
        raise LimitExceededError(
            limit="events_per_user",
            max_value=25,
            actual=26,
            message="This user already has 25 events.",
        )

    @router.get("/_test/payload-too-large")
    def _payload_too_large() -> None:
        raise PayloadTooLargeError("The CSV exceeds 1 MB.", max_bytes=1048576)

    @router.get("/_test/precondition-required")
    def _precondition_required() -> None:
        raise PreconditionRequiredError()

    @router.get("/_test/plan-unavailable")
    def _plan_unavailable() -> None:
        raise PlanGenerationUnavailableError()

    @router.get("/_test/boom")
    def _boom() -> None:
        raise RuntimeError("secret database connection string")

    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def test_unknown_route_returns_not_found_envelope() -> None:
    client = _make_test_client()
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Not found.",
            "details": {},
        }
    }


def test_validation_error_returns_422_envelope() -> None:
    client = _make_test_client()
    response = client.post("/_test/validate", json={"count": 0})

    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "validation_error"
    assert payload["error"]["message"] == "Request validation failed."
    fields = payload["error"]["details"]["fields"]
    assert len(fields) == 1
    assert fields[0]["path"] == "count"
    assert isinstance(fields[0]["message"], str)


def test_unhandled_exception_returns_500_without_internals() -> None:
    client = _make_test_client()
    response = client.get("/_test/boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_error",
            "message": "An internal server error occurred.",
            "details": {},
        }
    }
    assert "secret database" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_app_exceptions_return_contract_envelopes() -> None:
    client = _make_test_client()

    cases = [
        ("/_test/unauthorized", 401, "unauthorized", {}),
        ("/_test/not-found", 404, "not_found", {}),
        ("/_test/revision-conflict", 409, "revision_conflict", {"currentRevision": 5}),
        (
            "/_test/limit-exceeded",
            409,
            "limit_exceeded",
            {"limit": "events_per_user", "max": 25, "actual": 26},
        ),
        ("/_test/payload-too-large", 413, "payload_too_large", {"maxBytes": 1048576}),
        ("/_test/precondition-required", 428, "precondition_required", {}),
        ("/_test/plan-unavailable", 501, "plan_generation_unavailable", {}),
    ]

    for path, expected_status, expected_code, expected_details in cases:
        response = client.get(path)
        assert response.status_code == expected_status
        body = response.json()
        assert body["error"]["code"] == expected_code
        assert isinstance(body["error"]["message"], str) and body["error"]["message"]
        assert body["error"]["details"] == expected_details
