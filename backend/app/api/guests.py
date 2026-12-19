"""Step 2 (guests) endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, status
from fastapi.responses import Response

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import (
    CreateGuestRequest,
    Event,
    GuestResponses,
    ImportCommitRequest,
    ImportCommitResponse,
    ImportPreviewRequest,
    ImportPreviewResponse,
    OrganizerGuest,
    PatchGuestRequest,
    SaveGuestsRequest,
)
from app.domain.services import csv_import as csv_import_service
from app.domain.services import guests as guests_service
from app.domain.services.events import get_event_for_user
from app.domain.services.guest_csv import export_guests_csv

router = APIRouter(tags=["guests"])


@router.get("/events/{event_id}/guests.csv")
def download_guests_csv(
    event_id: EventIdPath, user_id: CurrentUser, repo: EventRepoDep
) -> Response:
    """Download the current guest list, including submitted RSVPs."""
    event = get_event_for_user(repo, user_id, event_id)
    return Response(
        export_guests_csv(event, repo.list_guests(event_id)),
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


@router.post(
    "/events/{event_id}/guests/import",
    response_model=ImportCommitResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_guests(
    event_id: EventIdPath,
    body: ImportCommitRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> ImportCommitResponse:
    """Commit a validated guest CSV, requiring explicit replacement for an existing list."""
    guests = csv_import_service.commit_guest_import(
        repo, user_id, event_id, body.csv, replace=body.replace
    )
    warnings = csv_import_service.parse_guests_csv(body.csv).warnings
    return ImportCommitResponse(imported=len(guests), warnings=warnings)


@router.get("/events/{event_id}/guests", response_model=list[OrganizerGuest])
def list_guests(
    event_id: EventIdPath, user_id: CurrentUser, repo: EventRepoDep
) -> list[OrganizerGuest]:
    guests = guests_service.list_organizer_guests(repo, user_id, event_id)
    return [OrganizerGuest.from_guest(guest) for guest in guests]


@router.post(
    "/events/{event_id}/guests",
    response_model=OrganizerGuest,
    status_code=status.HTTP_201_CREATED,
)
def add_guest(
    event_id: EventIdPath,
    body: CreateGuestRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> OrganizerGuest:
    guest = guests_service.add_organizer_guest(repo, user_id, event_id, body)
    return OrganizerGuest.from_guest(guest)


@router.patch("/events/{event_id}/guests/{guest_id}", response_model=OrganizerGuest)
def patch_guest(
    event_id: EventIdPath,
    guest_id: str,
    body: PatchGuestRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> OrganizerGuest:
    guest = guests_service.patch_organizer_guest(repo, user_id, event_id, guest_id, body)
    return OrganizerGuest.from_guest(guest)


@router.delete("/events/{event_id}/guests/{guest_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_guest(
    event_id: EventIdPath, guest_id: str, user_id: CurrentUser, repo: EventRepoDep
) -> None:
    guests_service.delete_organizer_guest(repo, user_id, event_id, guest_id)


@router.get("/events/{event_id}/responses", response_model=GuestResponses)
def get_responses(
    event_id: EventIdPath, user_id: CurrentUser, repo: EventRepoDep
) -> GuestResponses:
    return guests_service.response_counts(repo, user_id, event_id)
