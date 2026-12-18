"""Public no-login attendee endpoints for QR/code event check-in."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request

from app.config import Settings
from app.domain.public_models import AttendeeSeatAssignment, PublicEventOverview
from app.domain.services import public_attendee as public_service
from app.domain.services.rsvp import RsvpSubmission, save_rsvp
from app.repo.base import EventRepository
from app.storage.base import BlueprintStorage

router = APIRouter(prefix="/public", tags=["public"])

EventIdPath = Annotated[str, Path(pattern=r"^e_[A-Za-z0-9]{6,32}$")]


def get_event_repo(request: Request) -> EventRepository:
    """Resolve the configured EventRepository from application state."""
    return request.app.state.event_repo


def get_blueprint_storage(request: Request) -> BlueprintStorage:
    """Resolve the configured BlueprintStorage from application state."""
    return request.app.state.blueprint_storage


def get_settings(request: Request) -> Settings:
    """Resolve application Settings from application state."""
    return request.app.state.settings


EventRepoDep = Annotated[EventRepository, Depends(get_event_repo)]
StorageDep = Annotated[BlueprintStorage, Depends(get_blueprint_storage)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.post("/events/{event_id}/rsvp")
def submit_rsvp(event_id: EventIdPath, repo: EventRepoDep, body: RsvpSubmission) -> dict[str, str]:
    """Save an RSVP family to the event guest list."""
    return {"memberId": save_rsvp(repo, event_id, body)}


@router.get("/events/{event_id}", response_model=PublicEventOverview)
def get_public_event_overview(
    event_id: EventIdPath,
    repo: EventRepoDep,
    storage: StorageDep,
) -> PublicEventOverview:
    """Return venue halls, event timetable, and guest directory for QR/code check-in."""
    return public_service.get_public_event_overview(repo, storage, event_id)


@router.get("/events/{event_id}/seat", response_model=AttendeeSeatAssignment)
def lookup_guest_seat(
    event_id: EventIdPath,
    repo: EventRepoDep,
    storage: StorageDep,
    settings: SettingsDep,
    member_id: Annotated[str, Query(alias="memberId", min_length=1)],
    hall_id: Annotated[str, Query(alias="hallId", min_length=1)] = "hall_wedding",
) -> AttendeeSeatAssignment:
    """Return a guest's assigned table, seat, tablemates, and navigation steps."""
    return public_service.lookup_guest_seat(
        repo,
        storage,
        event_id,
        member_id,
        hall_id,
        senior_age=settings.senior_age,
    )
