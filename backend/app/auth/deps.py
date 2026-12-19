"""Authentication dependencies for dev and Cognito modes."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.auth.guest_token import verify_guest_token
from app.auth.jwt import CognitoJwtVerifier
from app.config import Settings
from app.domain.models import Guest
from app.errors import UnauthorizedError
from app.repo.base import EventRepository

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


def current_guest(request: Request) -> Guest:
    """Resolve the event-scoped guest identified by X-Guest-Token."""
    token = request.headers.get("X-Guest-Token", "")
    settings: Settings = request.app.state.settings
    claims = verify_guest_token(token, settings.guest_token_secret)
    if claims["eid"] != request.path_params.get("event_id"):
        raise UnauthorizedError(
            "Guest token is for a different event.", code="guest_token_required"
        )
    repo: EventRepository = request.app.state.event_repo
    guest = repo.get_guest(claims["eid"], claims["gid"])
    if guest is None or guest.claimed_at is None:
        raise UnauthorizedError("A valid guest token is required.", code="guest_token_required")
    return guest


CurrentGuest = Annotated[Guest, Depends(current_guest)]
