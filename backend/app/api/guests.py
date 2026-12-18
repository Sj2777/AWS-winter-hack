"""Step 2 (guests) endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header
from fastapi.responses import Response

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import (
    Event,
    ImportPreviewRequest,
    ImportPreviewResponse,
    SaveGuestsRequest,
)
from app.domain.services import csv_import as csv_import_service
from app.domain.services import guests as guests_service
from app.domain.services.events import get_event_for_user
from app.domain.services.guest_csv import export_guests_csv

router = APIRouter(tags=["guests"])


@router.get("/events/{event_id}/guests.csv")
def download_guests_csv(event_id: EventIdPath, user_id: CurrentUser, repo: EventRepoDep) -> Response:
    """Download the current guest list, including submitted RSVPs."""
    event = get_event_for_user(repo, user_id, event_id)
    return Response(
        export_guests_csv(event),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{event_id}-guests.csv"'},
    )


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


@router.post("/events/{event_id}/guests/import-preview", response_model=ImportPreviewResponse)
def preview_guest_import(
    event_id: EventIdPath,
    body: ImportPreviewRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> ImportPreviewResponse:
    """Parse CSV and return preview families, errors, and warnings without saving."""
    return csv_import_service.preview_guest_import(repo, user_id, event_id, body.csv)
