"""Tests for startup configuration validation."""

from __future__ import annotations

import pytest
from app.config import get_settings
from app.main import create_app
from app.repo.dynamodb import DynamoDBEventRepository
from app.repo.memory import InMemoryEventRepository


def test_defaults_when_cognito_and_table_vars_present(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("ENV", "AUTH_MODE", "SENIOR_AGE", "LOW_BUFFER_PCT", "DEBUG_ROUTES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv(
        "COGNITO_ISSUER", "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_x"
    )
    monkeypatch.setenv("COGNITO_CLIENT_ID", "client-123")
    monkeypatch.setenv("TABLE_NAME", "shaadi-dev-events")
    monkeypatch.setenv("BLUEPRINTS_BUCKET", "shaadi-dev-blueprints")

    settings = get_settings()

    assert settings.env == "prod"
    assert settings.auth_mode == "cognito"
    assert settings.senior_age == 60
    assert settings.low_buffer_pct == 5
    assert settings.debug_routes is False
    assert settings.table_name == "shaadi-dev-events"
    assert settings.blueprints_bucket == "shaadi-dev-blueprints"


def test_prod_fails_when_table_name_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv(
        "COGNITO_ISSUER", "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_x"
    )
    monkeypatch.setenv("COGNITO_CLIENT_ID", "client-123")
    monkeypatch.delenv("TABLE_NAME", raising=False)
    monkeypatch.setenv("BLUEPRINTS_BUCKET", "shaadi-dev-blueprints")

    with pytest.raises(RuntimeError, match="TABLE_NAME"):
        create_app()


def test_prod_fails_when_blueprints_bucket_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv(
        "COGNITO_ISSUER", "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_x"
    )
    monkeypatch.setenv("COGNITO_CLIENT_ID", "client-123")
    monkeypatch.setenv("TABLE_NAME", "shaadi-dev-events")
    monkeypatch.delenv("BLUEPRINTS_BUCKET", raising=False)

    with pytest.raises(RuntimeError, match="BLUEPRINTS_BUCKET"):
        create_app()


def test_repo_selection_from_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "local")
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.delenv("TABLE_NAME", raising=False)
    app_mem = create_app()
    assert isinstance(app_mem.state.event_repo, InMemoryEventRepository)

    monkeypatch.setenv("TABLE_NAME", "shaadi-local-events")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    app_ddb = create_app()
    assert isinstance(app_ddb.state.event_repo, DynamoDBEventRepository)


def test_cognito_mode_fails_when_issuer_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv("TABLE_NAME", "shaadi-dev-events")
    monkeypatch.setenv("BLUEPRINTS_BUCKET", "shaadi-dev-blueprints")
    monkeypatch.delenv("COGNITO_ISSUER", raising=False)
    monkeypatch.setenv("COGNITO_CLIENT_ID", "client-123")

    with pytest.raises(RuntimeError, match="COGNITO_ISSUER"):
        create_app()


def test_cognito_mode_fails_when_client_id_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("AUTH_MODE", "cognito")
    monkeypatch.setenv("TABLE_NAME", "shaadi-dev-events")
    monkeypatch.setenv("BLUEPRINTS_BUCKET", "shaadi-dev-blueprints")
    monkeypatch.setenv(
        "COGNITO_ISSUER", "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_x"
    )
    monkeypatch.delenv("COGNITO_CLIENT_ID", raising=False)

    with pytest.raises(RuntimeError, match="COGNITO_CLIENT_ID"):
        create_app()


def test_dev_auth_fails_when_env_is_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("ENV", "prod")

    with pytest.raises(RuntimeError, match="ENV=local"):
        create_app()


def test_dev_auth_fails_when_env_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.delenv("ENV", raising=False)

    with pytest.raises(RuntimeError, match="ENV=local"):
        create_app()


def test_dev_auth_succeeds_when_env_is_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_MODE", "dev")
    monkeypatch.setenv("ENV", "local")

    app = create_app()

    assert app.state.settings.auth_mode == "dev"
    assert app.state.settings.env == "local"
