"""Event CRUD and dashboard list endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status

from app.auth import CurrentUser
from app.domain.models import (
    ChangePhaseRequest,
    CreateEventRequest,
    Event,
    EventSummary,
    UpdateEventRequest,
)
from app.domain.services import events as event_service
from app.domain.services import phase as phase_service
from app.repo.base import EventRepository

router = APIRouter(prefix="/events", tags=["events"])

EventIdPath = Annotated[str, Path(pattern=r"^e_[A-Za-z0-9]{6,32}$")]


def get_event_repo(request: Request) -> EventRepository:
    """Resolve the configured EventRepository from application state."""
    return request.app.state.event_repo


EventRepoDep = Annotated[EventRepository, Depends(get_event_repo)]


@router.get("", response_model=list[EventSummary])
def list_events(user_id: CurrentUser, repo: EventRepoDep) -> list[EventSummary]:
    """List event summaries for the authenticated user."""
    return event_service.list_events(repo, user_id)


@router.post("", response_model=Event, status_code=status.HTTP_201_CREATED)
def create_event(
    body: CreateEventRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> Event:
    """Create a new empty event."""
    return event_service.create_event(repo, user_id, body)


@router.get("/{event_id}", response_model=Event)
def get_event(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> Event:
    """Fetch a full event owned by the authenticated user."""
    return event_service.get_event_for_user(repo, user_id, event_id)


@router.post("/{event_id}/phase", response_model=Event)
def change_event_phase(
    event_id: EventIdPath,
    body: ChangePhaseRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> Event:
    """Open, freeze, or reopen guest responses for an event."""
    event = event_service.get_event_for_user(repo, user_id, event_id)
    return phase_service.change_phase(repo, event, body.action, body.deadline)


@router.patch("/{event_id}", response_model=Event)
def update_event(
    event_id: EventIdPath,
    body: UpdateEventRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> Event:
    """Update event name and/or date without bumping revision."""
    return event_service.update_event(repo, user_id, event_id, body)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> Response:
    """Delete an event owned by the authenticated user and all its blueprint objects."""
    storage = request.app.state.blueprint_storage
    csv_storage = getattr(request.app.state, "guest_csv_storage", None)

    def cleanup(_blueprint) -> None:
        storage.delete_prefix(f"blueprints/{event_id}/")
        if csv_storage is not None:
            csv_storage.delete(event_id)

    event_service.delete_event(
        repo,
        user_id,
        event_id,
        on_delete_blueprint=cleanup,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
