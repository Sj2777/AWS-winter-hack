"""Tests for environment-scoped CORS middleware."""

from __future__ import annotations

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_cors_enabled_in_local_env() -> None:
    app = create_app(Settings(env="local", auth_mode="dev"))
    client = TestClient(app)

    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_disabled_in_prod_env() -> None:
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

    response = client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers
