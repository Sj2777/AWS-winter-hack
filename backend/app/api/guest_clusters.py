"""Guest cluster and invitation routes."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Request, status
from pydantic import Field

from app.auth import CurrentGuest
from app.domain.models import ClusterNeeds, ContractModel, Phase
from app.domain.public_models import PublicCluster, PublicInvite
from app.domain.services import clusters as cluster_service
from app.domain.services.phase import require_phase
from app.errors import AppError, NotFoundError
from app.repo.base import EventRepository

router = APIRouter(prefix="/public/events/{event_id}", tags=["guest-clusters"])
EventIdPath = str


class CreateClusterBody(ContractModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    add_guest_ids: list[str] = Field(default_factory=list, alias="addGuestIds", max_length=11)


class AddMemberBody(ContractModel):
    guest_id: str = Field(alias="guestId")


class PatchClusterBody(ContractModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    closed: bool | None = None
    needs: ClusterNeeds | None = None


def _context(request: Request, event_id: str, repo: EventRepository):
    stored = repo.get(event_id)
    if stored is None:
        raise NotFoundError("Event not found.")
    return stored.event


@router.post("/clusters", status_code=status.HTTP_201_CREATED)
def create_cluster(
    event_id: str, body: CreateClusterBody, request: Request, guest: CurrentGuest
) -> PublicCluster:
    repo: EventRepository = request.app.state.event_repo
    event = _context(request, event_id, repo)
    require_phase(event, Phase.COLLECTING)
    cluster = cluster_service.create_cluster(repo, event, guest, body.name, body.add_guest_ids)
    members = [g for g in repo.list_guests(event_id) if g.cluster_id == cluster.id]
    return PublicCluster.from_cluster(cluster, members)


@router.patch("/clusters/{cluster_id}", response_model=PublicCluster)
def patch_cluster(
    event_id: str, cluster_id: str, body: PatchClusterBody, request: Request, guest: CurrentGuest
) -> PublicCluster:
    repo: EventRepository = request.app.state.event_repo
    event = _context(request, event_id, repo)
    require_phase(event, Phase.COLLECTING)
    patch = body.model_dump(mode="json", by_alias=True, exclude_unset=True)
    cluster = cluster_service.patch_cluster(repo, event, guest, cluster_id, patch)
    return PublicCluster.from_cluster(
        cluster, [g for g in repo.list_guests(event_id) if g.cluster_id == cluster.id]
    )


@router.post("/clusters/{cluster_id}/members")
def add_member(
    event_id: str, cluster_id: str, body: AddMemberBody, request: Request, guest: CurrentGuest
) -> dict[str, str]:
    repo: EventRepository = request.app.state.event_repo
    return cluster_service.add_member(
        repo, _context(request, event_id, repo), guest, cluster_id, body.guest_id
    )


@router.delete("/clusters/{cluster_id}/members/{guest_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    event_id: str, cluster_id: str, guest_id: str, request: Request, guest: CurrentGuest
) -> None:
    repo: EventRepository = request.app.state.event_repo
    event = _context(request, event_id, repo)
    require_phase(event, Phase.COLLECTING)
    cluster = repo.get_cluster(event_id, cluster_id)
    if cluster is None:
        raise NotFoundError("Cluster not found.")
    if cluster.owner_id != guest.id:
        raise AppError(
            "Only the cluster owner can remove members.", code="not_cluster_owner", status_code=403
        )
    target = repo.get_guest(event_id, guest_id)
    if target is None or target.cluster_id != cluster_id:
        raise NotFoundError("Cluster member not found.")
    repo.leave_cluster(event_id, guest_id)


@router.post("/clusters/{cluster_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_cluster(event_id: str, cluster_id: str, request: Request, guest: CurrentGuest) -> None:
    repo: EventRepository = request.app.state.event_repo
    event = _context(request, event_id, repo)
    require_phase(event, Phase.COLLECTING)
    if guest.cluster_id != cluster_id:
        raise AppError(
            "You are not a member of this cluster.", code="not_cluster_member", status_code=403
        )
    repo.leave_cluster(event_id, guest.id)


@router.post("/invites/{invite_id}/accept", response_model=PublicInvite)
def accept_invite(
    event_id: str, invite_id: str, request: Request, guest: CurrentGuest
) -> PublicInvite:
    repo: EventRepository = request.app.state.event_repo
    invite = cluster_service.respond_invite(
        repo, _context(request, event_id, repo), guest, invite_id, True
    )
    return PublicInvite.from_invite(invite)


@router.post("/invites/{invite_id}/reject", response_model=PublicInvite)
def reject_invite(
    event_id: str, invite_id: str, request: Request, guest: CurrentGuest
) -> PublicInvite:
    repo: EventRepository = request.app.state.event_repo
    invite = cluster_service.respond_invite(
        repo, _context(request, event_id, repo), guest, invite_id, False
    )
    return PublicInvite.from_invite(invite)


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_invite(event_id: str, invite_id: str, request: Request, guest: CurrentGuest) -> None:
    repo: EventRepository = request.app.state.event_repo
    event = _context(request, event_id, repo)
    require_phase(event, Phase.COLLECTING)
    invite = repo.get_invite(event_id, invite_id)
    if invite is None:
        raise NotFoundError("Invite not found.")
    if invite.inviter_id != guest.id:
        raise AppError(
            "Only the inviter can cancel this invitation.", code="not_inviter", status_code=403
        )
    if invite.status == "pending":
        repo.update_invite(
            event_id, invite_id, {"status": "cancelled", "respondedAt": dt.datetime.now(dt.UTC)}
        )
