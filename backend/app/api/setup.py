"""Step 1 (setup) endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import Event, SaveSetupRequest
from app.domain.services import setup as setup_service

router = APIRouter(tags=["setup"])


@router.put("/events/{event_id}/setup", response_model=Event)
def save_setup(
    event_id: EventIdPath,
    body: SaveSetupRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> Event:
    """Save Step 1 setup (settings + tables), requiring If-Match and bumping revision."""
    return setup_service.save_setup(repo, user_id, event_id, body, if_match)
