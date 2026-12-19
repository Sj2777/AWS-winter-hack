"""Public no-login attendee endpoints for QR/code event check-in."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status
from pydantic import Field

from app.auth import CurrentGuest
from app.config import Settings
from app.domain.models import ContractModel, CreateDisputeRequest, Phase
from app.domain.public_models import (
    AttendeeSeatAssignment,
    PublicCluster,
    PublicDisputeReceipt,
    PublicEventOverview,
    PublicGuest,
    PublicInvite,
    PublicMeResponse,
)
from app.domain.services import claims as claims_service
from app.domain.services import disputes as dispute_service
from app.domain.services import phase as phase_service
from app.domain.services import public_attendee as public_service
from app.domain.services.rsvp import RsvpSubmission, save_rsvp
from app.repo.base import EventRepository
from app.storage.base import BlueprintStorage

router = APIRouter(prefix="/public", tags=["public"])


class ClaimBody(ContractModel):
    phone: str = Field(min_length=1, max_length=32)
    wheelchair: bool = False
    note: str = Field(default="", max_length=200)
    wants_to_sit_with: list[str] = Field(
        default_factory=list, alias="wantsToSitWith", max_length=10
    )


class LoginBody(ContractModel):
    pin: str = Field(pattern=r"^[0-9]{4}$")


class EditMeBody(ContractModel):
    phone: str | None = Field(default=None, min_length=1, max_length=32)
    wheelchair: bool | None = None
    note: str | None = Field(default=None, max_length=200)
    wants_to_sit_with: list[str] | None = Field(default=None, alias="wantsToSitWith", max_length=10)


EventIdPath = Annotated[str, Path(pattern=r"^e_[A-Za-z0-9]{6,32}$")]


def get_event_repo(request: Request) -> EventRepository:
    """Resolve the configured EventRepository from application state."""
    return request.app.state.event_repo


def get_blueprint_storage(request: Request) -> BlueprintStorage:
    """Resolve the configured BlueprintStorage from application state."""
    return request.app.state.blueprint_storage


def get_settings(request: Request) -> Settings:
    """Resolve application Settings from application state."""
    return request.app.state.settings


EventRepoDep = Annotated[EventRepository, Depends(get_event_repo)]
StorageDep = Annotated[BlueprintStorage, Depends(get_blueprint_storage)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.post("/events/{event_id}/rsvp")
def submit_rsvp(
    event_id: EventIdPath, repo: EventRepoDep, body: RsvpSubmission, request: Request
) -> dict[str, str]:
    """Save an RSVP family to the event guest list."""
    member_id = save_rsvp(repo, event_id, body)
    csv_storage = getattr(request.app.state, "guest_csv_storage", None)
    if csv_storage is not None:
        stored = repo.get(event_id)
        if stored is not None:
            csv_storage.save(stored.event)
    return {"memberId": member_id}


@router.get("/events/{event_id}", response_model=PublicEventOverview)
def get_public_event_overview(
    event_id: EventIdPath,
    repo: EventRepoDep,
    storage: StorageDep,
) -> PublicEventOverview:
    """Return venue halls, event timetable, and guest directory for QR/code check-in."""
    overview = public_service.get_public_event_overview(repo, storage, event_id)
    stored = repo.get(event_id)
    if stored is None:
        return overview
    event = stored.event
    return overview.model_copy(
        update={
            "phase": phase_service.effective_phase(event, dt.datetime.now(dt.UTC)).value,
            "deadline": event.settings.deadline,
            "sponsor_limit": event.settings.sponsor_limit,
            "max_cluster_size": event.settings.max_cluster_size,
            "directory": [
                {
                    "guestId": guest.id,
                    "name": guest.name,
                    "age": guest.age,
                    "claimed": guest.claimed_at is not None,
                }
                for guest in repo.list_guests(event_id)
                if guest.status in {"invited", "approved"}
            ],
        }
    )


@router.get("/events/{event_id}/seat", response_model=AttendeeSeatAssignment)
def lookup_guest_seat(
    event_id: EventIdPath,
    repo: EventRepoDep,
    storage: StorageDep,
    settings: SettingsDep,
    member_id: Annotated[str, Query(alias="memberId", min_length=1)],
    hall_id: Annotated[str, Query(alias="hallId", min_length=1)] = "hall_wedding",
) -> AttendeeSeatAssignment:
    """Return a guest's assigned table, seat, tablemates, and navigation steps."""
    return public_service.lookup_guest_seat(
        repo,
        storage,
        event_id,
        member_id,
        hall_id,
        senior_age=settings.senior_age,
    )


@router.post("/events/{event_id}/guests/{guest_id}/claim", status_code=status.HTTP_201_CREATED)
def claim_guest(
    event_id: EventIdPath, guest_id: str, body: ClaimBody, repo: EventRepoDep, settings: SettingsDep
) -> dict[str, str]:
    event = repo.get(event_id)
    if event is None:
        from app.errors import NotFoundError

        raise NotFoundError("Event not found.")
    result = claims_service.claim_guest(
        repo,
        event.event,
        guest_id,
        phone=body.phone,
        wheelchair=body.wheelchair,
        note=body.note,
        wants_to_sit_with=body.wants_to_sit_with,
        token_secret=settings.guest_token_secret,
    )
    return {"guestToken": result.token, "pin": result.pin}


@router.post("/events/{event_id}/guests/{guest_id}/login")
def login_guest(
    event_id: EventIdPath, guest_id: str, body: LoginBody, repo: EventRepoDep, settings: SettingsDep
) -> dict[str, str]:
    event = repo.get(event_id)
    if event is None:
        from app.errors import NotFoundError

        raise NotFoundError("Event not found.")
    token = claims_service.login_guest(
        repo, event.event, guest_id, body.pin, token_secret=settings.guest_token_secret
    )
    return {"guestToken": token}


@router.post(
    "/events/{event_id}/guests/{guest_id}/disputes",
    response_model=PublicDisputeReceipt,
    status_code=status.HTTP_201_CREATED,
)
def create_dispute(
    event_id: EventIdPath,
    guest_id: str,
    body: CreateDisputeRequest,
    repo: EventRepoDep,
) -> PublicDisputeReceipt:
    stored = repo.get(event_id)
    if stored is None:
        from app.errors import NotFoundError

        raise NotFoundError("Event not found.")
    dispute = dispute_service.create_dispute(repo, stored.event, guest_id, body)
    return PublicDisputeReceipt.from_dispute(dispute)


@router.get("/events/{event_id}/me", response_model=PublicMeResponse)
def get_me(event_id: EventIdPath, repo: EventRepoDep, guest: CurrentGuest) -> PublicMeResponse:
    stored = repo.get(event_id)
    if stored is None:
        from app.errors import NotFoundError

        raise NotFoundError("Event not found.")
    if phase_service.effective_phase(stored.event, dt.datetime.now(dt.UTC)) is not Phase.COLLECTING:
        stamp = dt.datetime.now(dt.UTC)
        for pending in repo.list_invites(event_id, status="pending"):
            repo.update_invite(event_id, pending.id, {"status": "cancelled", "respondedAt": stamp})
    cluster = repo.get_cluster(event_id, guest.cluster_id) if guest.cluster_id else None
    members = [g for g in repo.list_guests(event_id) if cluster and g.cluster_id == cluster.id]
    invites = repo.list_invites(event_id, guest_id=guest.id)
    return PublicMeResponse(
        guest=PublicGuest.from_guest(guest),
        cluster=PublicCluster.from_cluster(cluster, members) if cluster else None,
        incomingInvites=[PublicInvite.from_invite(i) for i in invites if i.invitee_id == guest.id],
        outgoingInvites=[PublicInvite.from_invite(i) for i in invites if i.inviter_id == guest.id],
    )


@router.put("/events/{event_id}/me", response_model=PublicGuest)
def update_me(
    event_id: EventIdPath, body: EditMeBody, repo: EventRepoDep, guest: CurrentGuest
) -> PublicGuest:
    event = repo.get(event_id)
    if event is None:
        from app.errors import NotFoundError

        raise NotFoundError("Event not found.")
    phase_service.require_phase(event.event, Phase.COLLECTING)
    patch = body.model_dump(mode="json", by_alias=True, exclude_unset=True)
    updated = repo.update_guest(event_id, guest.id, patch)
    return PublicGuest.from_guest(updated)
