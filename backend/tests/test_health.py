"""Tests for health endpoint."""

from __future__ import annotations

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_health_returns_200() -> None:
    app = create_app(
        Settings(
            env="prod",
            auth_mode="cognito",
            cognito_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_test",
            cognito_client_id="test-client-id",
            table_name="test-events",
            blueprints_bucket="test-blueprints",
        )
    )
    client = TestClient(app)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
