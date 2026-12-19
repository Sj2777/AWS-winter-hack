"""In-memory EventRepository implementation for local dev and tests."""

from __future__ import annotations

import copy
import datetime as dt
import threading
from typing import Any

from app.domain.models import (
    MAX_CLUSTERS_PER_EVENT,
    MAX_GUESTS_PER_EVENT,
    Blueprint,
    Cluster,
    Dispute,
    Event,
    EventSummary,
    Guest,
    Invite,
    Plan,
)
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
from app.repo.base import (
    UNSET,
    ConditionFailed,
    StoredEvent,
    _UnsetType,
    normalize_model_fields,
    utc_now_precise,
)
from app.repo.dynamodb import (
    DYNAMODB_MAX_ITEM_BYTES,
    _build_inputs_item,
    estimate_dynamodb_item_bytes,
)


class InMemoryEventRepository:
    """Thread-safe in-memory EventRepository that isolates stored objects via deep copy."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: dict[str, StoredEvent] = {}
        self._plans: dict[str, Plan] = {}
        self._published_plans: dict[str, Plan] = {}
        self._guests: dict[str, dict[str, Guest]] = {}
        self._clusters: dict[str, dict[str, Cluster]] = {}
        self._invites: dict[str, dict[str, Invite]] = {}
        self._disputes: dict[str, dict[str, Dispute]] = {}

    def _require_event(self, event_id: str) -> StoredEvent:
        stored = self._events.get(event_id)
        if stored is None:
            raise NotFoundError("Event not found.")
        return stored

    def _leave_cluster_locked(self, event_id: str, guest: Guest, now: dt.datetime) -> None:
        old_cid = guest.cluster_id
        if old_cid is None:
            return
        clusters = self._clusters.setdefault(event_id, {})
        guests = self._guests.setdefault(event_id, {})
        old_cluster = clusters.get(old_cid)

        updated_guest = guest.model_copy(
            update={
                "cluster_id": None,
                "cluster_joined_at": None,
                "updated_at": now,
            }
        )
        guests[guest.id] = updated_guest

        if old_cluster is None:
            return

        remaining = [
            g for g in guests.values() if g.cluster_id == old_cid and g.id != guest.id
        ]
        if not remaining:
            clusters.pop(old_cid, None)
            return

        if old_cluster.owner_id == guest.id:
            remaining.sort(key=lambda g: (g.cluster_joined_at or g.created_at, g.id))
            clusters[old_cid] = old_cluster.model_copy(
                update={
                    "owner_id": remaining[0].id,
                    "version": old_cluster.version + 1,
                }
            )
        else:
            clusters[old_cid] = old_cluster.model_copy(
                update={"version": old_cluster.version + 1}
            )

    def create(self, user_id: str, event: Event) -> Event:
        with self._lock:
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
        with self._lock:
            stored = self._events.get(event_id)
            if stored is None:
                return None
            return StoredEvent(owner_id=stored.owner_id, event=copy.deepcopy(stored.event))

    def list_by_user(self, user_id: str) -> list[EventSummary]:
        with self._lock:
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
        with self._lock:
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
        with self._lock:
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
        with self._lock:
            existing = self._events.get(event_id)
            if existing is None:
                raise NotFoundError("Event not found.")
            updated_event = copy.deepcopy(existing.event).model_copy(
                update={"blueprint": copy.deepcopy(blueprint), "updated_at": updated_at}
            )
            self._events[event_id] = StoredEvent(owner_id=existing.owner_id, event=updated_event)
            return copy.deepcopy(updated_event)

    def delete(self, event_id: str) -> bool:
        with self._lock:
            self._plans.pop(event_id, None)
            self._published_plans.pop(event_id, None)
            self._guests.pop(event_id, None)
            self._clusters.pop(event_id, None)
            self._invites.pop(event_id, None)
            self._disputes.pop(event_id, None)
            return self._events.pop(event_id, None) is not None

    # --- guests ---

    def put_guests(self, event_id: str, guests: list[Guest]) -> None:
        with self._lock:
            self._require_event(event_id)
            if not guests:
                return
            bucket = self._guests.setdefault(event_id, {})
            new_ids = {g.id for g in guests}
            projected = len(bucket.keys() | new_ids)
            if projected > MAX_GUESTS_PER_EVENT:
                raise LimitExceededError(
                    limit="guests_per_event",
                    max_value=MAX_GUESTS_PER_EVENT,
                    actual=projected,
                    message=f"Event cannot have more than {MAX_GUESTS_PER_EVENT} guests.",
                )
            for guest in guests:
                bucket[guest.id] = copy.deepcopy(guest)

    def get_guest(self, event_id: str, guest_id: str) -> Guest | None:
        with self._lock:
            guest = self._guests.get(event_id, {}).get(guest_id)
            return copy.deepcopy(guest) if guest is not None else None

    def list_guests(self, event_id: str) -> list[Guest]:
        with self._lock:
            return [
                copy.deepcopy(g)
                for g in sorted(self._guests.get(event_id, {}).values(), key=lambda x: x.id)
            ]

    def update_guest(
        self,
        event_id: str,
        guest_id: str,
        patch: dict[str, Any],
        *,
        expect: dict[str, Any] | None = None,
    ) -> Guest:
        with self._lock:
            bucket = self._guests.get(event_id, {})
            existing = bucket.get(guest_id)
            if existing is None:
                raise NotFoundError("Guest not found.")

            current_data = existing.model_dump(mode="json", by_alias=True)
            if expect:
                norm_expect = normalize_model_fields(Guest, expect)
                for key, expected_val in norm_expect.items():
                    actual_val = current_data.get(key)
                    if actual_val != expected_val:
                        raise ConditionFailed(
                            f"Guest field {key!r} did not match expected value.",
                            reason="expect_mismatch",
                        )

            norm_patch = normalize_model_fields(Guest, patch, forbidden_keys=frozenset({"id"}))
            if "updatedAt" not in norm_patch:
                norm_patch["updatedAt"] = utc_now_precise().isoformat().replace("+00:00", "Z")
            merged = {**current_data, **norm_patch}
            updated = Guest.model_validate(merged)
            bucket[guest_id] = copy.deepcopy(updated)
            return copy.deepcopy(updated)

    def delete_guest(self, event_id: str, guest_id: str) -> None:
        with self._lock:
            self._guests.get(event_id, {}).pop(guest_id, None)

    # --- clusters ---

    def get_cluster(self, event_id: str, cluster_id: str) -> Cluster | None:
        with self._lock:
            cluster = self._clusters.get(event_id, {}).get(cluster_id)
            return copy.deepcopy(cluster) if cluster is not None else None

    def list_clusters(self, event_id: str) -> list[Cluster]:
        with self._lock:
            return [
                copy.deepcopy(c)
                for c in sorted(self._clusters.get(event_id, {}).values(), key=lambda x: x.id)
            ]

    def create_cluster(
        self,
        event_id: str,
        cluster: Cluster,
        owner_id: str,
        add_guest_ids: list[str],
    ) -> Cluster:
        with self._lock:
            stored = self._require_event(event_id)
            cap = stored.event.settings.max_cluster_size
            clusters = self._clusters.setdefault(event_id, {})
            guests = self._guests.setdefault(event_id, {})

            if cluster.id in clusters:
                raise ConditionFailed(
                    f"Cluster {cluster.id!r} already exists.",
                    reason="cluster_exists",
                )
            if len(clusters) >= MAX_CLUSTERS_PER_EVENT:
                raise LimitExceededError(
                    limit="clusters_per_event",
                    max_value=MAX_CLUSTERS_PER_EVENT,
                    actual=len(clusters) + 1,
                    message=f"Event cannot have more than {MAX_CLUSTERS_PER_EVENT} clusters.",
                )

            member_ids = [owner_id]
            for gid in add_guest_ids:
                if gid not in member_ids:
                    member_ids.append(gid)

            if len(member_ids) > cap:
                raise ConditionFailed(
                    f"Cluster size {len(member_ids)} exceeds maxClusterSize {cap}.",
                    reason="cluster_full",
                )

            for gid in member_ids:
                guest = guests.get(gid)
                if guest is None:
                    raise NotFoundError(f"Guest {gid!r} not found.")
                if guest.cluster_id is not None:
                    raise ConditionFailed(
                        f"Guest {gid!r} is already in cluster {guest.cluster_id!r}.",
                        reason="already_in_cluster",
                    )

            now = utc_now_precise()
            stored_cluster = copy.deepcopy(cluster).model_copy(
                update={"owner_id": owner_id, "version": cluster.version}
            )
            clusters[stored_cluster.id] = stored_cluster
            for offset, gid in enumerate(member_ids):
                joined_at = now + dt.timedelta(microseconds=offset)
                guests[gid] = guests[gid].model_copy(
                    update={
                        "cluster_id": stored_cluster.id,
                        "cluster_joined_at": joined_at,
                        "updated_at": joined_at,
                    }
                )
            return copy.deepcopy(stored_cluster)

    def update_cluster(
        self,
        event_id: str,
        cluster_id: str,
        patch: dict[str, Any],
        *,
        expected_version: int,
    ) -> Cluster:
        with self._lock:
            clusters = self._clusters.get(event_id, {})
            existing = clusters.get(cluster_id)
            if existing is None:
                raise NotFoundError("Cluster not found.")
            if existing.version != expected_version:
                raise ConditionFailed(
                    f"Cluster version mismatch: expected {expected_version}, "
                    f"got {existing.version}.",
                    reason="version_mismatch",
                )
            norm_patch = normalize_model_fields(
                Cluster,
                patch,
                forbidden_keys=frozenset({"id", "version", "createdAt"}),
            )
            merged = {
                **existing.model_dump(mode="json", by_alias=True),
                **norm_patch,
                "version": expected_version + 1,
            }
            updated = Cluster.model_validate(merged)
            clusters[cluster_id] = copy.deepcopy(updated)
            return copy.deepcopy(updated)

    def join_cluster(self, event_id: str, guest_id: str, cluster_id: str) -> Cluster:
        with self._lock:
            stored = self._require_event(event_id)
            cap = stored.event.settings.max_cluster_size
            guests = self._guests.setdefault(event_id, {})
            clusters = self._clusters.setdefault(event_id, {})

            guest = guests.get(guest_id)
            if guest is None:
                raise NotFoundError("Guest not found.")
            target = clusters.get(cluster_id)
            if target is None:
                raise NotFoundError("Cluster not found.")

            if guest.cluster_id == cluster_id:
                return copy.deepcopy(target)
            if target.closed:
                raise ConditionFailed("Cluster is closed.", reason="cluster_closed")

            member_count = sum(1 for g in guests.values() if g.cluster_id == cluster_id)
            if member_count >= cap:
                raise ConditionFailed("Cluster is full.", reason="cluster_full")

            now = utc_now_precise()
            if guest.cluster_id is not None:
                self._leave_cluster_locked(event_id, guest, now)
                guest = guests[guest_id]

            guests[guest_id] = guest.model_copy(
                update={
                    "cluster_id": cluster_id,
                    "cluster_joined_at": now,
                    "updated_at": now,
                }
            )
            updated_target = target.model_copy(update={"version": target.version + 1})
            clusters[cluster_id] = updated_target
            return copy.deepcopy(updated_target)

    def leave_cluster(self, event_id: str, guest_id: str) -> None:
        with self._lock:
            guest = self._guests.get(event_id, {}).get(guest_id)
            if guest is None:
                raise NotFoundError("Guest not found.")
            if guest.cluster_id is None:
                return
            self._leave_cluster_locked(event_id, guest, utc_now_precise())

    def delete_cluster(self, event_id: str, cluster_id: str) -> None:
        with self._lock:
            self._clusters.get(event_id, {}).pop(cluster_id, None)

    # --- invites ---

    def put_invite(self, event_id: str, invite: Invite) -> None:
        with self._lock:
            self._require_event(event_id)
            self._invites.setdefault(event_id, {})[invite.id] = copy.deepcopy(invite)

    def get_invite(self, event_id: str, invite_id: str) -> Invite | None:
        with self._lock:
            invite = self._invites.get(event_id, {}).get(invite_id)
            return copy.deepcopy(invite) if invite is not None else None

    def list_invites(
        self,
        event_id: str,
        *,
        guest_id: str | None = None,
        cluster_id: str | None = None,
        status: str | None = None,
    ) -> list[Invite]:
        with self._lock:
            result: list[Invite] = []
            for inv in sorted(self._invites.get(event_id, {}).values(), key=lambda x: x.id):
                if guest_id is not None and guest_id not in (inv.inviter_id, inv.invitee_id):
                    continue
                if cluster_id is not None and inv.cluster_id != cluster_id:
                    continue
                if status is not None and inv.status != status:
                    continue
                result.append(copy.deepcopy(inv))
            return result

    def update_invite(
        self,
        event_id: str,
        invite_id: str,
        patch: dict[str, Any],
    ) -> Invite:
        with self._lock:
            bucket = self._invites.get(event_id, {})
            existing = bucket.get(invite_id)
            if existing is None:
                raise NotFoundError("Invite not found.")
            norm_patch = normalize_model_fields(
                Invite,
                patch,
                forbidden_keys=frozenset(
                    {"id", "clusterId", "inviterId", "inviteeId", "createdAt"}
                ),
            )
            merged = {**existing.model_dump(mode="json", by_alias=True), **norm_patch}
            updated = Invite.model_validate(merged)
            bucket[invite_id] = copy.deepcopy(updated)
            return copy.deepcopy(updated)

    # --- disputes ---

    def put_dispute(self, event_id: str, dispute: Dispute) -> None:
        with self._lock:
            self._require_event(event_id)
            self._disputes.setdefault(event_id, {})[dispute.id] = copy.deepcopy(dispute)

    def list_disputes(
        self,
        event_id: str,
        status: str | None = None,
    ) -> list[Dispute]:
        with self._lock:
            result: list[Dispute] = []
            for dispute in sorted(self._disputes.get(event_id, {}).values(), key=lambda x: x.id):
                if status is not None and dispute.status != status:
                    continue
                result.append(copy.deepcopy(dispute))
            return result

    def update_dispute(
        self,
        event_id: str,
        dispute_id: str,
        patch: dict[str, Any],
    ) -> Dispute:
        with self._lock:
            bucket = self._disputes.get(event_id, {})
            existing = bucket.get(dispute_id)
            if existing is None:
                raise NotFoundError("Dispute not found.")
            norm_patch = normalize_model_fields(
                Dispute,
                patch,
                forbidden_keys=frozenset({"id", "guestId", "createdAt"}),
            )
            merged = {**existing.model_dump(mode="json", by_alias=True), **norm_patch}
            updated = Dispute.model_validate(merged)
            bucket[dispute_id] = copy.deepcopy(updated)
            return copy.deepcopy(updated)

    # --- plans ---

    def save_plan(self, event_id: str, plan: Plan) -> Plan:
        with self._lock:
            if event_id not in self._events:
                raise NotFoundError("Event not found.")
            stored_plan = copy.deepcopy(plan)
            self._plans[event_id] = stored_plan
            return copy.deepcopy(stored_plan)

    def get_latest_plan(self, event_id: str) -> Plan | None:
        with self._lock:
            plan = self._plans.get(event_id)
            return copy.deepcopy(plan) if plan is not None else None

    def save_published_plan(self, event_id: str, plan: Plan) -> Plan:
        with self._lock:
            if event_id not in self._events:
                raise NotFoundError("Event not found.")
            stored_plan = copy.deepcopy(plan)
            self._published_plans[event_id] = stored_plan
            return copy.deepcopy(stored_plan)

    def get_published_plan(self, event_id: str) -> Plan | None:
        with self._lock:
            plan = self._published_plans.get(event_id)
            return copy.deepcopy(plan) if plan is not None else None
