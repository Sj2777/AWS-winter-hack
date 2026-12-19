"""Pytest configuration for backend tests."""

from __future__ import annotations

import os

import pytest

# Allow `from app.main import create_app` during test collection without Cognito env vars.
os.environ.setdefault("ENV", "local")
os.environ.setdefault("AUTH_MODE", "dev")


@pytest.fixture(autouse=True)
def isolate_local_event_storage(monkeypatch):
    """Keep API tests independent of local development CSV files."""
    from app import main
    from app.repo.memory import InMemoryEventRepository

    monkeypatch.setattr(
        main,
        "LocalCsvEventRepository",
        lambda _directory: InMemoryEventRepository(),
        raising=False,
    )

