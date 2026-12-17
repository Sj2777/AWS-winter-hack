"""In-memory EventRepository implementation for local dev and tests."""

from __future__ import annotations

import copy

from app.domain.models import Event, EventSummary
from app.errors import NotFoundError, RevisionConflictError
from app.repo.base import StoredEvent


class InMemoryEventRepository:
    """Thread-unsafe in-memory EventRepository that isolates stored objects via deep copy."""

    def __init__(self) -> None:
        self._events: dict[str, StoredEvent] = {}

    def create(self, user_id: str, event: Event) -> Event:
        if event.id in self._events:
            raise ValueError(f"Event {event.id!r} already exists.")
        stored = StoredEvent(owner_id=user_id, event=copy.deepcopy(event))
        self._events[event.id] = stored
        return copy.deepcopy(stored.event)

    def get(self, event_id: str) -> StoredEvent | None:
        stored = self._events.get(event_id)
        if stored is None:
            return None
        return StoredEvent(owner_id=stored.owner_id, event=copy.deepcopy(stored.event))

    def list_by_user(self, user_id: str) -> list[EventSummary]:
        summaries: list[EventSummary] = []
        for stored in self._events.values():
            if stored.owner_id != user_id:
                continue
            ev = stored.event
            member_count = sum(len(family.members) for family in ev.families)
            summaries.append(
                EventSummary(
                    id=ev.id,
                    name=ev.name,
                    date=ev.date,
                    updatedAt=ev.updated_at,
                    memberCount=member_count,
                    tableCount=len(ev.tables),
                )
            )
        summaries.sort(key=lambda s: s.updated_at, reverse=True)
        return summaries

    def save_inputs(self, event: Event, expected_revision: int) -> Event:
        existing = self._events.get(event.id)
        if existing is None:
            raise NotFoundError("Event not found.")
        current_revision = existing.event.revision
        if current_revision != expected_revision:
            raise RevisionConflictError(current_revision=current_revision)

        updated_event = copy.deepcopy(event).model_copy(update={"revision": expected_revision + 1})
        self._events[event.id] = StoredEvent(owner_id=existing.owner_id, event=updated_event)
        return copy.deepcopy(updated_event)

    def delete(self, event_id: str) -> bool:
        return self._events.pop(event_id, None) is not None
