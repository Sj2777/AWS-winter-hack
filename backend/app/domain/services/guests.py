"""Domain service for Step 2 (guests) saves."""

from __future__ import annotations

import datetime as dt

from app.domain.models import MAX_MEMBERS_PER_EVENT, Event, SaveGuestsRequest
from app.domain.services.events import get_event_for_user
from app.domain.services.setup import parse_if_match
from app.errors import LimitExceededError, RevisionConflictError
from app.repo.base import EventRepository


def save_guests(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    body: SaveGuestsRequest,
    if_match: str | None,
) -> Event:
    """Replace event families and constraints if owned by user_id and If-Match matches."""
    event = get_event_for_user(repo, user_id, event_id)
    expected_revision = parse_if_match(if_match)

    total_members = sum(len(family.members) for family in body.families)
    if total_members > MAX_MEMBERS_PER_EVENT:
        raise LimitExceededError(
            limit="members_per_event",
            max_value=MAX_MEMBERS_PER_EVENT,
            actual=total_members,
            message=f"Event cannot exceed {MAX_MEMBERS_PER_EVENT} members.",
        )

    if event.revision != expected_revision:
        raise RevisionConflictError(current_revision=event.revision)

    updated = event.model_copy(
        update={
            "families": body.families,
            "constraints": body.constraints,
            "updated_at": dt.datetime.now(dt.UTC).replace(microsecond=0),
        }
    )
    return repo.save_inputs(updated, expected_revision)
