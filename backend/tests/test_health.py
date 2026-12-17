"""Tests for health endpoint."""

from __future__ import annotations

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_health_returns_200() -> None:
    app = create_app(Settings(env="prod", auth_mode="cognito"))
    client = TestClient(app)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
