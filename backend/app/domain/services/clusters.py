"""Guest cluster and invitation operations."""

from __future__ import annotations

import datetime as dt
import secrets
from dataclasses import dataclass

from app.domain.models import Cluster, Event, Guest, Invite, Phase
from app.domain.services.phase import require_phase
from app.errors import AppError, NotFoundError
from app.repo.base import ConditionFailed, EventRepository


@dataclass(frozen=True)
class JoinResult:
    cluster: Cluster | None
    cluster_full: bool = False


def _error(code: str, message: str, status: int = 409) -> AppError:
    return AppError(message, code=code, status_code=status)


def _member(
    repo: EventRepository, event_id: str, guest_id: str, cluster_id: str
) -> tuple[Guest, Cluster]:
    guest = repo.get_guest(event_id, guest_id)
    cluster = repo.get_cluster(event_id, cluster_id)
    if guest is None or cluster is None:
        raise NotFoundError("Cluster or guest not found.")
    if guest.cluster_id != cluster_id:
        raise _error("not_cluster_member", "You are not a member of this cluster.", 403)
    return guest, cluster


def create_cluster(
    repo: EventRepository, event: Event, owner: Guest, name: str | None, add_ids: list[str]
) -> Cluster:
    require_phase(event, Phase.COLLECTING)
    if owner.cluster_id:
        raise _error("already_in_cluster", "You are already in a cluster.")
    guests = [repo.get_guest(event.id, gid) for gid in add_ids]
    if any(g is None for g in guests):
        raise NotFoundError("Guest not found.")
    for guest in guests:
        if guest and guest.status not in {"invited", "approved"}:
            raise _error("not_addable", "Pending guests cannot join a cluster.")
        if guest and guest.claimed_at is not None:
            raise _error(
                "claimed_guest_requires_invite", "Claimed guests must be invited separately."
            )
        if guest and guest.cluster_id is not None:
            raise _error(
                "member_of_other_cluster", "Unclaimed guest already belongs to another cluster."
            )
    now = dt.datetime.now(dt.UTC)
    cluster = Cluster(
        id=f"c_{secrets.token_hex(6)}",
        name=(name or f"{owner.name}'s group"),
        ownerId=owner.id,
        createdAt=now,
    )
    return repo.create_cluster(event.id, cluster, owner.id, add_ids)


def add_member(
    repo: EventRepository, event: Event, actor: Guest, cluster_id: str, target_id: str
) -> dict[str, str]:
    require_phase(event, Phase.COLLECTING)
    _, cluster = _member(repo, event.id, actor.id, cluster_id)
    target = repo.get_guest(event.id, target_id)
    if target is None:
        raise NotFoundError("Guest not found.")
    if target.status not in {"invited", "approved"}:
        raise _error("not_addable", "Pending or rejected guests cannot be added.")
    members = [g for g in repo.list_guests(event.id) if g.cluster_id == cluster_id]
    if len(members) >= event.settings.max_cluster_size:
        raise _error("cluster_full", "Cluster has reached its size limit.")
    if target.claimed_at is None:
        if target.cluster_id is not None:
            raise _error(
                "member_of_other_cluster", "Unclaimed guest already belongs to another cluster."
            )
        repo.join_cluster(event.id, target_id, cluster_id)
        return {"result": "added"}
    if target.cluster_id == cluster_id:
        return {"result": "added"}
    invite = Invite(
        id=f"i_{secrets.token_hex(6)}",
        clusterId=cluster_id,
        inviterId=actor.id,
        inviteeId=target_id,
        status="pending",
        createdAt=dt.datetime.now(dt.UTC),
    )
    repo.put_invite(event.id, invite)
    return {"result": "invited", "inviteId": invite.id}


def patch_cluster(
    repo: EventRepository, event: Event, actor: Guest, cluster_id: str, patch: dict
) -> Cluster:
    require_phase(event, Phase.COLLECTING)
    _, cluster = _member(repo, event.id, actor.id, cluster_id)
    allowed = set(patch)
    if not allowed or allowed - {"name", "closed", "needs"}:
        raise _error("validation_error", "Invalid cluster fields.", 422)
    if allowed & {"name", "closed"} and cluster.owner_id != actor.id:
        raise _error(
            "not_cluster_owner", "Only the owner can change the name or close the cluster.", 403
        )
    return repo.update_cluster(event.id, cluster_id, patch, expected_version=cluster.version)


def respond_invite(
    repo: EventRepository, event: Event, guest: Guest, invite_id: str, accept: bool
) -> Invite:
    require_phase(event, Phase.COLLECTING)
    invite = repo.get_invite(event.id, invite_id)
    if invite is None:
        raise NotFoundError("Invite not found.")
    if invite.invitee_id != guest.id:
        raise _error("not_invitee", "Only the invited guest can respond.", 403)
    if invite.status != "pending":
        raise _error("invite_not_pending", "This invitation is no longer pending.")
    now = dt.datetime.now(dt.UTC)
    if accept:
        try:
            repo.join_cluster(event.id, guest.id, invite.cluster_id)
        except ConditionFailed as exc:
            code = exc.reason or "cluster_full"
            raise _error(code, str(exc)) from None
    return repo.update_invite(
        event.id,
        invite_id,
        {"status": "accepted" if accept else "rejected", "respondedAt": now},
    )


def join_or_create_sponsor_cluster(
    repo: EventRepository, event: Event, sponsor_id: str, guest_id: str
) -> JoinResult:
    """Place an approved plus-one with their sponsor when cluster capacity allows."""
    sponsor = repo.get_guest(event.id, sponsor_id)
    guest = repo.get_guest(event.id, guest_id)
    if sponsor is None or guest is None:
        raise NotFoundError("Sponsor or plus-one not found.")
    if guest.status != "approved" or guest.source != "plusone":
        raise _error(
            "invalid_plusone", "Only an approved plus-one can join a sponsor cluster.", 422
        )
    if sponsor.cluster_id is None:
        now = dt.datetime.now(dt.UTC)
        cluster = Cluster(
            id=f"c_{secrets.token_hex(6)}",
            name=f"{sponsor.name}'s group",
            ownerId=sponsor.id,
            createdAt=now,
        )
        try:
            return JoinResult(repo.create_cluster(event.id, cluster, sponsor.id, [guest.id]))
        except ConditionFailed as exc:
            if exc.reason in {"cluster_full", "already_in_cluster"}:
                return JoinResult(None, cluster_full=True)
            raise
    try:
        cluster = repo.join_cluster(event.id, guest.id, sponsor.cluster_id)
        return JoinResult(cluster)
    except ConditionFailed as exc:
        if exc.reason in {"cluster_full", "cluster_closed"}:
            return JoinResult(repo.get_cluster(event.id, sponsor.cluster_id), cluster_full=True)
        raise
