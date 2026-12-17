"""Repository protocol and shared record types for events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.domain.models import Event, EventSummary


@dataclass(frozen=True)
class StoredEvent:
    """An event paired with its owning user ID."""

    owner_id: str
    event: Event


class EventRepository(Protocol):
    """Persistence contract for events."""

    def create(self, user_id: str, event: Event) -> Event:
        """Persist a new event owned by user_id and return the stored event."""
        ...

    def get(self, event_id: str) -> StoredEvent | None:
        """Fetch an event and its owner by event_id, or None if not found."""
        ...

    def list_by_user(self, user_id: str) -> list[EventSummary]:
        """Return summaries for all events owned by user_id."""
        ...

    def save_inputs(self, event: Event, expected_revision: int) -> Event:
        """Save updated event inputs if stored revision matches expected_revision.

        Increments revision by 1 on success. Raises NotFoundError if the event
        does not exist, or RevisionConflictError carrying the current revision
        if expected_revision does not match.
        """
        ...

    def delete(self, event_id: str) -> bool:
        """Delete an event by event_id. Returns True if deleted, False if absent."""
        ...
