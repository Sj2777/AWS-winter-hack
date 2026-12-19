"""Public identity disputes and organizer resolution."""

from __future__ import annotations

import datetime as dt
import secrets

from app.domain.models import (
    CreateDisputeRequest,
    Dispute,
    Event,
    OrganizerDispute,
    Phase,
    ResolveDisputeRequest,
)
from app.domain.services.events import get_event_for_user
from app.domain.services.phase import require_phase
from app.errors import AppError, NotFoundError
from app.repo.base import EventRepository


def create_dispute(
    repo: EventRepository, event: Event, guest_id: str, body: CreateDisputeRequest
) -> Dispute:
    require_phase(event, Phase.COLLECTING)
    guest = repo.get_guest(event.id, guest_id)
    if guest is None:
        raise NotFoundError("Guest not found.")
    if guest.claimed_at is None:
        raise AppError(
            "Only a claimed guest name can be disputed.", code="not_claimed", status_code=409
        )
    dispute = Dispute(
        id=f"d_{secrets.token_hex(6)}",
        guestId=guest_id,
        claimantPhone=body.phone,
        incumbentPhone=guest.phone,
        note=body.note,
        createdAt=dt.datetime.now(dt.UTC),
    )
    repo.put_dispute(event.id, dispute)
    return dispute


def list_organizer_disputes(
    repo: EventRepository, user_id: str, event_id: str
) -> list[OrganizerDispute]:
    get_event_for_user(repo, user_id, event_id)
    guests = {guest.id: guest for guest in repo.list_guests(event_id)}
    result: list[OrganizerDispute] = []
    for dispute in repo.list_disputes(event_id):
        guest = guests.get(dispute.guest_id)
        if guest is None:
            continue
        result.append(
            OrganizerDispute(
                id=dispute.id,
                guestId=guest.id,
                guestName=guest.name,
                incumbentPhone=dispute.incumbent_phone or guest.phone,
                claimantPhone=dispute.claimant_phone,
                note=dispute.note,
                status=dispute.status,
                resolution=dispute.resolution,
                createdAt=dispute.created_at,
                resolvedAt=dispute.resolved_at,
            )
        )
    return result


def resolve_dispute(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    dispute_id: str,
    body: ResolveDisputeRequest,
) -> Dispute:
    event = get_event_for_user(repo, user_id, event_id)
    dispute = next((d for d in repo.list_disputes(event_id) if d.id == dispute_id), None)
    if dispute is None:
        raise NotFoundError("Dispute not found.")
    if dispute.status != "open":
        raise AppError(
            "This dispute is already resolved.", code="dispute_resolved", status_code=409
        )
    guest = repo.get_guest(event_id, dispute.guest_id)
    if guest is None:
        raise NotFoundError("Guest not found.")
    now = dt.datetime.now(dt.UTC)
    if body.winner == "claimant":
        if guest.cluster_id:
            repo.leave_cluster(event_id, guest.id)
        for invite in repo.list_invites(event_id, guest_id=guest.id, status="pending"):
            repo.update_invite(event_id, invite.id, {"status": "cancelled", "respondedAt": now})
        repo.update_guest(
            event_id,
            guest.id,
            {
                "claimedAt": None,
                "phone": None,
                "pinHash": None,
                "pinSalt": None,
                "failedPinAttempts": 0,
                "pinLockedUntil": None,
                "wantsToSitWith": [],
                "note": "",
            },
        )
    resolved = repo.update_dispute(
        event_id,
        dispute_id,
        {"status": "resolved", "resolution": body.winner, "resolvedAt": now},
    )
    repo.save_inputs(event.model_copy(update={"updated_at": now}), event.revision)
    return resolved
