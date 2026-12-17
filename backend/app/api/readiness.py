"""Readiness summary endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.config import Settings
from app.domain.models import Readiness
from app.domain.services import readiness as readiness_service

router = APIRouter(tags=["readiness"])


@router.get("/events/{event_id}/readiness", response_model=Readiness)
def get_readiness(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> Readiness:
    """Return guest/table readiness summary for the event."""
    settings: Settings = request.app.state.settings
    return readiness_service.get_event_readiness(
        repo,
        user_id,
        event_id,
        senior_age=settings.senior_age,
        low_buffer_pct=settings.low_buffer_pct,
    )
