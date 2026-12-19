"""Repository protocol, exceptions, and shared helpers for events and redesign entities."""

from __future__ import annotations

import datetime as dt
import threading
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from app.domain.models import (
    Blueprint,
    Cluster,
    Dispute,
    Event,
    EventSummary,
    Guest,
    Invite,
    Plan,
)
from app.errors import NotFoundError


class _UnsetType:
    """Sentinel type for omitted optional patch fields."""


UNSET = _UnsetType()

NotFound = NotFoundError


class ConditionFailed(Exception):
    """Raised when a conditional repository write fails."""

    def __init__(
        self,
        message: str = "Conditional write failed.",
        *,
        reason: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.reason = reason


@dataclass(frozen=True)
class StoredEvent:
    """An event paired with its owning user ID."""

    owner_id: str
    event: Event


_UTC_LOCK = threading.Lock()
_LAST_UTC_NOW: dt.datetime | None = None


def utc_now_precise() -> dt.datetime:
    """Return strictly monotonic UTC datetime with microsecond precision for stable ordering."""
    global _LAST_UTC_NOW
    with _UTC_LOCK:
        now = dt.datetime.now(dt.UTC)
        if _LAST_UTC_NOW is not None and now <= _LAST_UTC_NOW:
            now = _LAST_UTC_NOW + dt.timedelta(microseconds=1)
        _LAST_UTC_NOW = now
        return now


def serialize_patch_value(value: Any) -> Any:
    """Convert Pydantic values, datetimes, and nested models into JSON-safe primitives."""
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, dt.datetime):
        aware = value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)
        return aware.astimezone(dt.UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, list):
        return [serialize_patch_value(item) for item in value]
    if isinstance(value, dict):
        return {k: serialize_patch_value(v) for k, v in value.items()}
    return value


def normalize_model_fields(
    model_cls: type[BaseModel],
    data: dict[str, Any],
    *,
    forbidden_keys: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Map snake_case field names or aliases to canonical JSON/alias keys."""
    mapping: dict[str, str] = {}
    for field_name, field_info in model_cls.model_fields.items():
        canonical = field_info.alias or field_name
        mapping[field_name] = canonical
        mapping[canonical] = canonical

    normalized: dict[str, Any] = {}
    for raw_key, raw_value in data.items():
        canonical = mapping.get(raw_key)
        if canonical is None:
            raise ValueError(f"Unknown field {raw_key!r} for {model_cls.__name__}.")
        if canonical in forbidden_keys:
            raise ValueError(f"Field {canonical!r} cannot be updated via patch.")
        normalized[canonical] = serialize_patch_value(raw_value)
    return normalized


class EventRepository(Protocol):
    """Persistence contract for events and redesign entities."""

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

    def update_metadata(
        self,
        event_id: str,
        *,
        name: str | _UnsetType = UNSET,
        date: dt.date | None | _UnsetType = UNSET,
        updated_at: dt.datetime,
    ) -> Event:
        """Update only name/date and updated_at without bumping revision."""
        ...

    def set_blueprint(
        self,
        event_id: str,
        blueprint: Blueprint | None,
        *,
        updated_at: dt.datetime,
    ) -> Event:
        """Set or clear blueprint and updated_at without bumping revision."""
        ...

    def delete(self, event_id: str) -> bool:
        """Delete an event by event_id. Returns True if deleted, False if absent."""
        ...

    # guests
    def put_guests(self, event_id: str, guests: list[Guest]) -> None:
        """Batch-write guests for event_id without bumping event revision."""
        ...

    def get_guest(self, event_id: str, guest_id: str) -> Guest | None:
        """Fetch a single guest by event_id and guest_id, or None."""
        ...

    def list_guests(self, event_id: str) -> list[Guest]:
        """List all guests for event_id."""
        ...

    def update_guest(
        self,
        event_id: str,
        guest_id: str,
        patch: dict[str, Any],
        *,
        expect: dict[str, Any] | None = None,
    ) -> Guest:
        """Conditionally update a guest without bumping event revision."""
        ...

    def delete_guest(self, event_id: str, guest_id: str) -> None:
        """Delete a guest (idempotent) without bumping event revision."""
        ...

    # clusters
    def get_cluster(self, event_id: str, cluster_id: str) -> Cluster | None:
        """Fetch a single cluster by event_id and cluster_id, or None."""
        ...

    def list_clusters(self, event_id: str) -> list[Cluster]:
        """List all clusters for event_id."""
        ...

    def create_cluster(
        self,
        event_id: str,
        cluster: Cluster,
        owner_id: str,
        add_guest_ids: list[str],
    ) -> Cluster:
        """Atomically create a cluster and assign owner + add_guest_ids to it."""
        ...

    def update_cluster(
        self,
        event_id: str,
        cluster_id: str,
        patch: dict[str, Any],
        *,
        expected_version: int,
    ) -> Cluster:
        """Conditionally update a cluster when version == expected_version."""
        ...

    def join_cluster(self, event_id: str, guest_id: str, cluster_id: str) -> Cluster:
        """Atomically move guest into cluster (checking closed + cap, leaving old cluster)."""
        ...

    def leave_cluster(self, event_id: str, guest_id: str) -> None:
        """Atomically remove guest from their cluster, transferring owner or deleting if empty."""
        ...

    def delete_cluster(self, event_id: str, cluster_id: str) -> None:
        """Delete a cluster (idempotent) without bumping event revision."""
        ...

    # invites
    def put_invite(self, event_id: str, invite: Invite) -> None:
        """Persist an invite without bumping event revision."""
        ...

    def get_invite(self, event_id: str, invite_id: str) -> Invite | None:
        """Fetch a single invite by event_id and invite_id, or None."""
        ...

    def list_invites(
        self,
        event_id: str,
        *,
        guest_id: str | None = None,
        cluster_id: str | None = None,
        status: str | None = None,
    ) -> list[Invite]:
        """List invites for event_id with optional filtering."""
        ...

    def update_invite(
        self,
        event_id: str,
        invite_id: str,
        patch: dict[str, Any],
    ) -> Invite:
        """Update an invite without bumping event revision."""
        ...

    # disputes
    def put_dispute(self, event_id: str, dispute: Dispute) -> None:
        """Persist an identity dispute without bumping event revision."""
        ...

    def list_disputes(
        self,
        event_id: str,
        status: str | None = None,
    ) -> list[Dispute]:
        """List disputes for event_id, optionally filtered by status."""
        ...

    def update_dispute(
        self,
        event_id: str,
        dispute_id: str,
        patch: dict[str, Any],
    ) -> Dispute:
        """Update a dispute without bumping event revision."""
        ...

    # plans
    def save_plan(self, event_id: str, plan: Plan) -> Plan:
        """Persist the latest generated seating plan for event_id."""
        ...

    def get_latest_plan(self, event_id: str) -> Plan | None:
        """Return the latest persisted seating plan for event_id, or None."""
        ...

    def save_published_plan(self, event_id: str, plan: Plan) -> Plan:
        """Persist the published seating plan (PLAN#PUBLISHED) for event_id."""
        ...

    def get_published_plan(self, event_id: str) -> Plan | None:
        """Return the published seating plan for event_id, or None."""
        ...
