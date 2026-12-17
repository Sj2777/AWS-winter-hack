"""Pytest configuration for backend tests."""

from __future__ import annotations

import os

# Allow `from app.main import create_app` during test collection without Cognito env vars.
os.environ.setdefault("ENV", "local")
os.environ.setdefault("AUTH_MODE", "dev")
