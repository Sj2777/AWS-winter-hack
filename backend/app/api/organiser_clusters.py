"""Organiser cluster and constraint endpoints."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter
from pydantic import Field, model_validator

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import (
    Cluster,
    ClusterNeeds,
    Constraint,
    ContractModel,
    GuestId,
    TableId,
)
from app.errors import AppError, NotFoundError
from app.repo.base import ConditionFailed, StoredEvent

router = APIRouter(tags=["organiser-clusters"])


class ClusterMemberResponse(ContractModel):
    id: GuestId
    name: str
    age: int
    wheelchair: bool
    claimed: bool


class ClusterResponse(ContractModel):
    id: str
    name: str
    owner_id: GuestId = Field(alias="ownerId")
    needs: ClusterNeeds
    closed: bool
    pinned_table_id: TableId | None = Field(alias="pinnedTableId")
    version: int
    created_at: dt.datetime = Field(alias="createdAt")
    members: list[ClusterMemberResponse]


class ClusterControl(ContractModel):
    closed: bool | None = None
    pinned_table_id: TableId | None = Field(default=None, alias="pinnedTableId")

    @model_validator(mode="after")
    def _validate_closed(self) -> ClusterControl:
        if "closed" in self.model_fields_set and self.closed is None:
            raise ValueError("closed cannot be null.")
        return self


def _owned_event(repo: EventRepoDep, user_id: str, event_id: str) -> StoredEvent:
    stored = repo.get(event_id)
    if stored is None or stored.owner_id != user_id:
        raise NotFoundError("Event not found.")
    return stored


def _cluster_response(
    cluster: Cluster,
    members: list,
) -> ClusterResponse:
    return ClusterResponse(
        id=cluster.id,
        name=cluster.name,
        ownerId=cluster.owner_id,
        needs=cluster.needs,
        closed=cluster.closed,
        pinnedTableId=cluster.pinned_table_id,
        version=cluster.version,
        createdAt=cluster.created_at,
        members=[
            ClusterMemberResponse(
                id=member.id,
                name=member.name,
                age=member.age,
                wheelchair=member.wheelchair,
                claimed=member.claimed_at is not None,
            )
            for member in members
        ],
    )


@router.get("/events/{event_id}/clusters", response_model=list[ClusterResponse])
def list_clusters(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> list[ClusterResponse]:
    _owned_event(repo, user_id, event_id)
    guests = repo.list_guests(event_id)
    return [
        _cluster_response(
            cluster,
            [guest for guest in guests if guest.cluster_id == cluster.id],
        )
        for cluster in repo.list_clusters(event_id)
    ]


@router.patch(
    "/events/{event_id}/clusters/{cid}",
    response_model=ClusterResponse,
)
def control_cluster(
    event_id: EventIdPath,
    cid: str,
    body: ClusterControl,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> ClusterResponse:
    stored = _owned_event(repo, user_id, event_id)
    cluster = repo.get_cluster(event_id, cid)
    if cluster is None:
        raise NotFoundError("Cluster not found.")

    patch = body.model_dump(mode="json", by_alias=True, exclude_unset=True)
    pin_changed = (
        "pinned_table_id" in body.model_fields_set
        and body.pinned_table_id != cluster.pinned_table_id
    )
    if (
        pin_changed
        and body.pinned_table_id is not None
        and body.pinned_table_id not in {table.id for table in stored.event.tables}
    ):
        raise AppError(
            "invalid pinnedTableId",
            code="validation_error",
            status_code=422,
        )

    try:
        updated = repo.update_cluster(
            event_id,
            cid,
            patch,
            expected_version=cluster.version,
        )
    except ConditionFailed as exc:
        raise AppError(
            "version_conflict",
            code="conflict",
            status_code=409,
        ) from exc

    if pin_changed:
        repo.save_inputs(stored.event, stored.event.revision)

    members = [
        guest
        for guest in repo.list_guests(event_id)
        if guest.cluster_id == cid
    ]
    return _cluster_response(updated, members)


@router.put(
    "/events/{event_id}/constraints",
    response_model=list[Constraint],
)
def replace_constraints(
    event_id: EventIdPath,
    body: list[Constraint],
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> list[Constraint]:
    stored = _owned_event(repo, user_id, event_id)
    ids = [constraint.id for constraint in body]
    if len(ids) != len(set(ids)):
        raise AppError(
            "duplicate constraint id",
            code="validation_error",
            status_code=422,
        )
    for constraint in body:
        for guest_id in constraint.member_ids:
            if repo.get_guest(event_id, guest_id) is None:
                raise AppError(
                    "unknown guest",
                    code="validation_error",
                    status_code=422,
                )

    event = stored.event.model_copy(update={"constraints": body})
    repo.save_inputs(event, stored.event.revision)
    return body
