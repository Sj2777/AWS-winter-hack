"""In-memory EventRepository implementation for local dev and tests."""

from __future__ import annotations

import copy
import datetime as dt
from typing import Any

from app.domain.models import Blueprint, Cluster, Dispute, Event, EventSummary, Guest, Invite, Plan
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
from app.repo.base import UNSET, StoredEvent, _UnsetType
from app.repo.dynamodb import (
    DYNAMODB_MAX_ITEM_BYTES,
    _build_inputs_item,
    estimate_dynamodb_item_bytes,
)


class InMemoryEventRepository:
    """Thread-unsafe in-memory EventRepository that isolates stored objects via deep copy."""

    def __init__(self) -> None:
        self._events: dict[str, StoredEvent] = {}
        self._plans: dict[str, Plan] = {}

    def create(self, user_id: str, event: Event) -> Event:
        if event.id in self._events:
            raise ValueError(f"Event {event.id!r} already exists.")
        item_bytes = estimate_dynamodb_item_bytes(_build_inputs_item(user_id, event))
        if item_bytes > DYNAMODB_MAX_ITEM_BYTES:
            raise LimitExceededError(
                limit="event_item_bytes",
                max_value=DYNAMODB_MAX_ITEM_BYTES,
                actual=item_bytes,
                message="Event data exceeds the maximum item size.",
            )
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

        updated_event = copy.deepcopy(existing.event).model_copy(
            update={
                "settings": copy.deepcopy(event.settings),
                "tables": copy.deepcopy(event.tables),
                "families": copy.deepcopy(event.families),
                "constraints": copy.deepcopy(event.constraints),
                "updated_at": event.updated_at,
                "revision": expected_revision + 1,
            }
        )
        item_bytes = estimate_dynamodb_item_bytes(
            _build_inputs_item(existing.owner_id, updated_event)
        )
        if item_bytes > DYNAMODB_MAX_ITEM_BYTES:
            raise LimitExceededError(
                limit="event_item_bytes",
                max_value=DYNAMODB_MAX_ITEM_BYTES,
                actual=item_bytes,
                message="Event data exceeds the maximum item size.",
            )
        self._events[event.id] = StoredEvent(owner_id=existing.owner_id, event=updated_event)
        return copy.deepcopy(updated_event)

    def update_metadata(
        self,
        event_id: str,
        *,
        name: str | _UnsetType = UNSET,
        date: dt.date | None | _UnsetType = UNSET,
        updated_at: dt.datetime,
    ) -> Event:
        existing = self._events.get(event_id)
        if existing is None:
            raise NotFoundError("Event not found.")
        updates: dict[str, Any] = {"updated_at": updated_at}
        if not isinstance(name, _UnsetType):
            updates["name"] = name
        if not isinstance(date, _UnsetType):
            updates["date"] = date
        updated_event = copy.deepcopy(existing.event).model_copy(update=updates)
        self._events[event_id] = StoredEvent(owner_id=existing.owner_id, event=updated_event)
        return copy.deepcopy(updated_event)

    def set_blueprint(
        self,
        event_id: str,
        blueprint: Blueprint | None,
        *,
        updated_at: dt.datetime,
    ) -> Event:
        existing = self._events.get(event_id)
        if existing is None:
            raise NotFoundError("Event not found.")
        updated_event = copy.deepcopy(existing.event).model_copy(
            update={"blueprint": copy.deepcopy(blueprint), "updated_at": updated_at}
        )
        self._events[event_id] = StoredEvent(owner_id=existing.owner_id, event=updated_event)
        return copy.deepcopy(updated_event)

    def delete(self, event_id: str) -> bool:
        self._plans.pop(event_id, None)
        return self._events.pop(event_id, None) is not None

    def save_plan(self, event_id: str, plan: Plan) -> None:
        if event_id not in self._events:
            raise NotFoundError("Event not found.")
        stored_plan = copy.deepcopy(plan)
        self._plans[event_id] = stored_plan

    def get_latest_plan(self, event_id: str) -> Plan | None:
        plan = self._plans.get(event_id)
        if plan is None:
            return None
        return copy.deepcopy(plan)

    def put_guests(self, event_id: str, guests: list[Guest]) -> None:
        raise NotImplementedError

    def get_guest(self, event_id: str, guest_id: str) -> Guest | None:
        raise NotImplementedError

    def list_guests(self, event_id: str) -> list[Guest]:
        raise NotImplementedError

    def update_guest(
        self, event_id: str, guest_id: str, patch: dict, *, expect: dict | None = None
    ) -> Guest:
        raise NotImplementedError

    def delete_guest(self, event_id: str, guest_id: str) -> None:
        raise NotImplementedError

    def get_cluster(self, event_id: str, cluster_id: str) -> Cluster | None:
        raise NotImplementedError

    def list_clusters(self, event_id: str) -> list[Cluster]:
        raise NotImplementedError

    def create_cluster(
        self, event_id: str, cluster: Cluster, owner_id: str, add_guest_ids: list[str]
    ) -> Cluster:
        raise NotImplementedError

    def update_cluster(
        self, event_id: str, cluster_id: str, patch: dict, *, expected_version: int
    ) -> Cluster:
        raise NotImplementedError

    def join_cluster(self, event_id: str, guest_id: str, cluster_id: str) -> Cluster:
        raise NotImplementedError

    def leave_cluster(self, event_id: str, guest_id: str) -> None:
        raise NotImplementedError

    def delete_cluster(self, event_id: str, cluster_id: str) -> None:
        raise NotImplementedError

    def put_invite(self, event_id: str, invite: Invite) -> None:
        raise NotImplementedError

    def get_invite(self, event_id: str, invite_id: str) -> Invite | None:
        raise NotImplementedError

    def list_invites(
        self,
        event_id: str,
        *,
        guest_id: str | None = None,
        cluster_id: str | None = None,
        status: str | None = None,
    ) -> list[Invite]:
        raise NotImplementedError

    def update_invite(self, event_id: str, invite_id: str, patch: dict) -> Invite:
        raise NotImplementedError

    def put_dispute(self, event_id: str, d: Dispute) -> None:
        raise NotImplementedError

    def list_disputes(self, event_id: str, status: str | None = None) -> list[Dispute]:
        raise NotImplementedError

    def update_dispute(self, event_id: str, dispute_id: str, patch: dict) -> Dispute:
        raise NotImplementedError

    def save_published_plan(self, event_id: str, plan: Plan) -> None:
        raise NotImplementedError

    def get_published_plan(self, event_id: str) -> Plan | None:
        raise NotImplementedError
