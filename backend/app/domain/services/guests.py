"""Domain service for Step 2 (guests) saves."""

from __future__ import annotations

import datetime as dt
import secrets

from app.domain.models import (
    MAX_MEMBERS_PER_EVENT,
    CreateGuestRequest,
    Event,
    Guest,
    GuestResponses,
    PatchGuestRequest,
    SaveGuestsRequest,
)
from app.domain.services.events import get_event_for_user
from app.domain.services.setup import parse_if_match
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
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


def _bump_revision(repo: EventRepository, event: Event) -> Event:
    updated = event.model_copy(update={"updated_at": dt.datetime.now(dt.UTC)})
    return repo.save_inputs(updated, event.revision)


def list_organizer_guests(repo: EventRepository, user_id: str, event_id: str) -> list[Guest]:
    get_event_for_user(repo, user_id, event_id)
    return repo.list_guests(event_id)


def add_organizer_guest(
    repo: EventRepository, user_id: str, event_id: str, body: CreateGuestRequest
) -> Guest:
    event = get_event_for_user(repo, user_id, event_id)
    now = dt.datetime.now(dt.UTC)
    guest = Guest(
        id=f"g_{secrets.token_hex(6)}",
        name=body.name,
        age=body.age,
        source="csv",
        status="invited",
        familySide=body.family_side,
        vipTier=body.vip_tier,
        wheelchair=body.wheelchair,
        createdAt=now,
        updatedAt=now,
    )
    repo.put_guests(event_id, [guest])
    _bump_revision(repo, event)
    return guest


def patch_organizer_guest(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    guest_id: str,
    body: PatchGuestRequest,
) -> Guest:
    event = get_event_for_user(repo, user_id, event_id)
    guest = repo.get_guest(event_id, guest_id)
    if guest is None:
        raise NotFoundError("Guest not found.")
    patch = body.model_dump(mode="json", by_alias=True, exclude_unset=True)
    updated = repo.update_guest(event_id, guest_id, patch)
    _bump_revision(repo, event)
    return updated


def delete_organizer_guest(
    repo: EventRepository, user_id: str, event_id: str, guest_id: str
) -> None:
    event = get_event_for_user(repo, user_id, event_id)
    guest = repo.get_guest(event_id, guest_id)
    if guest is None:
        raise NotFoundError("Guest not found.")
    if guest.cluster_id:
        repo.leave_cluster(event_id, guest_id)
    now = dt.datetime.now(dt.UTC)
    for invite in repo.list_invites(event_id, guest_id=guest_id, status="pending"):
        repo.update_invite(event_id, invite.id, {"status": "cancelled", "respondedAt": now})
    repo.delete_guest(event_id, guest_id)
    _bump_revision(repo, event)


def response_counts(repo: EventRepository, user_id: str, event_id: str) -> GuestResponses:
    get_event_for_user(repo, user_id, event_id)
    guests = repo.list_guests(event_id)
    claimed = sum(g.claimed_at is not None for g in guests)
    clustered = sum(g.cluster_id is not None for g in guests)
    return GuestResponses(
        total=len(guests),
        claimed=claimed,
        unclaimed=len(guests) - claimed,
        inCluster=clustered,
        unclustered=len(guests) - clustered,
        pendingQueue=sum(g.status == "pending" for g in guests),
        openDisputes=sum(d.status == "open" for d in repo.list_disputes(event_id)),
    )
