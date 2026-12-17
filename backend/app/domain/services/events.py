"""Domain service layer for event CRUD, list, and ownership enforcement."""

from __future__ import annotations

import datetime as dt
import secrets
from collections.abc import Callable

from app.domain.models import (
    MAX_EVENTS_PER_USER,
    Blueprint,
    CreateEventRequest,
    Event,
    EventSummary,
    Settings,
    UpdateEventRequest,
)
from app.errors import LimitExceededError, NotFoundError
from app.repo.base import UNSET, EventRepository, _UnsetType


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def _new_event_id() -> str:
    return f"e_{secrets.token_hex(6)}"


def get_event_for_user(repo: EventRepository, user_id: str, event_id: str) -> Event:
    """Return the event if it exists and is owned by user_id; otherwise raise NotFoundError."""
    stored = repo.get(event_id)
    if stored is None or stored.owner_id != user_id:
        raise NotFoundError("Event not found.")
    return stored.event


def list_events(repo: EventRepository, user_id: str) -> list[EventSummary]:
    """List event summaries owned by user_id (newest updatedAt first)."""
    return repo.list_by_user(user_id)


def create_event(
    repo: EventRepository,
    user_id: str,
    req: CreateEventRequest,
) -> Event:
    """Create a new empty event for user_id, enforcing the per-user event limit."""
    existing = repo.list_by_user(user_id)
    if len(existing) >= MAX_EVENTS_PER_USER:
        raise LimitExceededError(
            limit="events_per_user",
            max_value=MAX_EVENTS_PER_USER,
            actual=len(existing) + 1,
            message=f"This user already has {MAX_EVENTS_PER_USER} events.",
        )

    now = _utc_now()
    event = Event(
        id=_new_event_id(),
        name=req.name,
        date=req.date,
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=Settings(expectedGuests=None, defaultSeatsPerTable=10),
        tables=[],
        blueprint=None,
        families=[],
        constraints=[],
    )
    return repo.create(user_id, event)


def update_event(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    req: UpdateEventRequest,
) -> Event:
    """Update event name and/or date without bumping revision."""
    get_event_for_user(repo, user_id, event_id)

    name: str | _UnsetType = req.name if "name" in req.model_fields_set else UNSET
    date: dt.date | None | _UnsetType = req.date if "date" in req.model_fields_set else UNSET
    return repo.update_metadata(
        event_id,
        name=name,
        date=date,
        updated_at=_utc_now(),
    )


def delete_event(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    *,
    on_delete_blueprint: Callable[[Blueprint], None] | None = None,
) -> None:
    """Delete an event owned by user_id, invoking the blueprint cleanup hook if present."""
    event = get_event_for_user(repo, user_id, event_id)
    # BE-9 hook: remove the S3 blueprint object before deleting the event records.
    if event.blueprint is not None and on_delete_blueprint is not None:
        on_delete_blueprint(event.blueprint)
    if not repo.delete(event_id):
        raise NotFoundError("Event not found.")
