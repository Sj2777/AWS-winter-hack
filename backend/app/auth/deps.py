"""Authentication dependencies for dev and Cognito modes."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.auth.jwt import CognitoJwtVerifier
from app.config import Settings
from app.errors import UnauthorizedError

_UNAUTHORIZED_MSG = "A valid bearer token is required."


def current_user(request: Request) -> str:
    """Resolve the authenticated user ID or fail closed with 401."""
    settings: Settings = request.app.state.settings

    if settings.auth_mode == "dev":
        if settings.env != "local":
            raise UnauthorizedError("Dev auth is not permitted outside local environment.")
        dev_user = request.headers.get("X-Dev-User")
        if dev_user is None or not dev_user.strip():
            raise UnauthorizedError("A valid X-Dev-User header is required.")
        user_id = dev_user.strip()
        request.state.user_id = user_id
        return user_id

    if settings.auth_mode == "cognito":
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            raise UnauthorizedError(_UNAUTHORIZED_MSG)
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise UnauthorizedError(_UNAUTHORIZED_MSG)
        verifier: CognitoJwtVerifier | None = getattr(request.app.state, "jwt_verifier", None)
        if verifier is None:
            raise UnauthorizedError(_UNAUTHORIZED_MSG)
        user_id = verifier.verify_access_token(token.strip())
        request.state.user_id = user_id
        return user_id

    raise UnauthorizedError(_UNAUTHORIZED_MSG)


CurrentUser = Annotated[str, Depends(current_user)]
