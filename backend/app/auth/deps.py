"""Authentication dependencies for dev and Cognito modes."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings
from app.errors import UnauthorizedError


def current_user(request: Request) -> str:
    """Resolve the authenticated user ID or fail closed with 401."""
    settings: Settings = request.app.state.settings

    if settings.auth_mode == "dev":
        if settings.env != "local":
            raise UnauthorizedError("Dev auth is not permitted outside local environment.")
        dev_user = request.headers.get("X-Dev-User")
        if dev_user is None or not dev_user.strip():
            raise UnauthorizedError("A valid X-Dev-User header is required.")
        return dev_user.strip()

    # Cognito JWT verification is implemented in BE-3; fail closed for now.
    raise UnauthorizedError("A valid bearer token is required.")


CurrentUser = Annotated[str, Depends(current_user)]
