"""Tests for current_user authentication dependency."""

from __future__ import annotations

from app.auth import CurrentUser
from app.config import Settings
from app.main import create_app
from fastapi import APIRouter
from fastapi.testclient import TestClient


def _make_auth_client(settings: Settings) -> TestClient:
    app = create_app(settings)
    router = APIRouter()

    @router.get("/_test/whoami")
    def _whoami(user_id: CurrentUser) -> dict[str, str]:
        return {"userId": user_id}

    app.include_router(router)
    return TestClient(app)


def test_dev_auth_accepts_x_dev_user() -> None:
    client = _make_auth_client(Settings(env="local", auth_mode="dev"))
    response = client.get("/_test/whoami", headers={"X-Dev-User": "user-123"})

    assert response.status_code == 200
    assert response.json() == {"userId": "user-123"}


def test_dev_auth_rejects_missing_header() -> None:
    client = _make_auth_client(Settings(env="local", auth_mode="dev"))
    response = client.get("/_test/whoami")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_dev_auth_rejects_blank_header() -> None:
    client = _make_auth_client(Settings(env="local", auth_mode="dev"))
    response = client.get("/_test/whoami", headers={"X-Dev-User": "   "})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_cognito_mode_rejects_x_dev_user() -> None:
    client = _make_auth_client(
        Settings(
            env="prod",
            auth_mode="cognito",
            cognito_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_test",
            cognito_client_id="test-client-id",
            table_name="test-events",
            blueprints_bucket="test-blueprints",
        )
    )
    response = client.get("/_test/whoami", headers={"X-Dev-User": "user-123"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
