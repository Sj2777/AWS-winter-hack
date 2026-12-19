"""Organiser queue endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import Field

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import (
    ContractModel,
    Event,
    GuestId,
    OrganizerGuest,
)
from app.domain.services import clusters as clusters_service
from app.errors import AppError, NotFoundError
from app.repo.base import StoredEvent

router = APIRouter(tags=["queue"])


class QueueGroup(ContractModel):
    sponsor_id: GuestId | None = Field(alias="sponsorId")
    sponsor_name: str = Field(alias="sponsorName")
    guests: list[OrganizerGuest]
    plus_one_count: int = Field(alias="plusOneCount")
    cluster_full: bool = Field(alias="clusterFull")


class QueueDecision(ContractModel):
    guest_ids: list[GuestId] = Field(alias="guestIds", min_length=1)
    decision: Literal["approve", "reject"]


class QueueDecisionResult(ContractModel):
    updated: list[OrganizerGuest]
    cluster_full: list[GuestId] = Field(alias="clusterFull")


def _owned_event(repo: EventRepoDep, user_id: str, event_id: str) -> StoredEvent:
    stored = repo.get(event_id)
    if stored is None or stored.owner_id != user_id:
        raise NotFoundError("Event not found.")
    return stored


def _cluster_full(event: Event, repo: EventRepoDep, sponsor_id: str) -> bool:
    sponsor = repo.get_guest(event.id, sponsor_id)
    if sponsor is None or sponsor.cluster_id is None:
        return False
    cluster = repo.get_cluster(event.id, sponsor.cluster_id)
    if cluster is None:
        return False
    member_count = sum(
        guest.cluster_id == sponsor.cluster_id
        for guest in repo.list_guests(event.id)
    )
    return cluster.closed or member_count >= event.settings.max_cluster_size


@router.get("/events/{event_id}/queue", response_model=list[QueueGroup])
def get_queue(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> list[QueueGroup]:
    stored = _owned_event(repo, user_id, event_id)
    guests = repo.list_guests(event_id)
    pending = [guest for guest in guests if guest.status == "pending"]
    groups: dict[str | None, list] = {}
    for guest in pending:
        key = guest.sponsor_id if guest.source == "plusone" else None
        groups.setdefault(key, []).append(guest)

    result: list[QueueGroup] = []
    for sponsor_id, group in sorted(
        groups.items(),
        key=lambda item: "" if item[0] is None else item[0],
    ):
        sponsor = repo.get_guest(event_id, sponsor_id) if sponsor_id else None
        plus_one_count = sum(
            1
            for guest in guests
            if guest.source == "plusone"
            and guest.sponsor_id == sponsor_id
            and guest.status != "rejected"
        )
        result.append(
            QueueGroup(
                sponsorId=sponsor_id,
                sponsorName=sponsor.name if sponsor else "Walk-ins",
                guests=[
                    OrganizerGuest.from_guest(guest)
                    for guest in sorted(group, key=lambda item: item.name)
                ],
                plusOneCount=plus_one_count,
                clusterFull=_cluster_full(stored.event, repo, sponsor_id)
                if sponsor_id
                else False,
            )
        )
    return result


@router.post("/events/{event_id}/queue/decide", response_model=QueueDecisionResult)
def decide_queue(
    event_id: EventIdPath,
    body: QueueDecision,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> QueueDecisionResult:
    stored = _owned_event(repo, user_id, event_id)
    guests_by_id = {guest.id: guest for guest in repo.list_guests(event_id)}
    for guest_id in body.guest_ids:
        if guest_id not in guests_by_id:
            raise NotFoundError("Guest not found.")
    for guest_id in body.guest_ids:
        if guests_by_id[guest_id].status != "pending":
            raise AppError(
                "not_pending",
                code="conflict",
                status_code=409,
            )

    cluster_full: list[str] = []
    for guest_id in body.guest_ids:
        guest = guests_by_id[guest_id]
        status = "approved" if body.decision == "approve" else "rejected"
        repo.update_guest(
            event_id,
            guest_id,
            {"status": status},
            expect={"status": "pending"},
        )
        if body.decision == "approve" and guest.source == "plusone":
            result = clusters_service.join_or_create_sponsor_cluster(
                repo,
                stored.event,
                guest.sponsor_id,
                guest_id,
            )
            if result.cluster_full:
                cluster_full.append(guest_id)

    repo.save_inputs(stored.event, stored.event.revision)
    updated = [
        OrganizerGuest.from_guest(repo.get_guest(event_id, guest_id))
        for guest_id in body.guest_ids
    ]
    return QueueDecisionResult(updated=updated, clusterFull=cluster_full)
