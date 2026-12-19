"""Organizer identity dispute routes."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import OrganizerDispute, ResolveDisputeRequest
from app.domain.services import disputes as dispute_service

router = APIRouter(tags=["disputes"])


@router.get("/events/{event_id}/disputes", response_model=list[OrganizerDispute])
def list_disputes(
    event_id: EventIdPath, user_id: CurrentUser, repo: EventRepoDep
) -> list[OrganizerDispute]:
    return dispute_service.list_organizer_disputes(repo, user_id, event_id)


@router.post("/events/{event_id}/disputes/{dispute_id}/resolve", response_model=OrganizerDispute)
def resolve_dispute(
    event_id: EventIdPath,
    dispute_id: str,
    body: ResolveDisputeRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> OrganizerDispute:
    dispute = dispute_service.resolve_dispute(repo, user_id, event_id, dispute_id, body)
    guest = repo.get_guest(event_id, dispute.guest_id)
    return OrganizerDispute(
        id=dispute.id,
        guestId=dispute.guest_id,
        guestName=guest.name if guest else "",
        incumbentPhone=dispute.incumbent_phone or (guest.phone if guest else None),
        claimantPhone=dispute.claimant_phone,
        note=dispute.note,
        status=dispute.status,
        resolution=dispute.resolution,
        createdAt=dispute.created_at,
        resolvedAt=dispute.resolved_at,
    )
