"""Step 2 (guests) endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import Event, SaveGuestsRequest
from app.domain.services import guests as guests_service

router = APIRouter(tags=["guests"])


@router.put("/events/{event_id}/guests", response_model=Event)
def save_guests(
    event_id: EventIdPath,
    body: SaveGuestsRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> Event:
    """Save Step 2 guests (families + constraints), requiring If-Match and bumping revision."""
    return guests_service.save_guests(repo, user_id, event_id, body, if_match)
