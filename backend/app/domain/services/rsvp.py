"""Persist public RSVP submissions as event guest families."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field

from app.domain.models import (
    MAX_MEMBERS_PER_EVENT,
    MAX_MEMBERS_PER_FAMILY,
    ContractModel,
    Family,
    Member,
    MemberId,
)
from app.errors import AppError, LimitExceededError, NotFoundError, RevisionConflictError
from app.repo.base import EventRepository


class RsvpMember(ContractModel):
    id: MemberId
    name: str = Field(min_length=1, max_length=80)
    age: int = Field(ge=0, le=120)
    uncertain: bool
    wheelchair: bool
    warm_preferred: bool = Field(alias="warmPreferred")


class RsvpSubmission(ContractModel):
    primary_name: str = Field(alias="primaryName", min_length=1, max_length=80)
    side: Literal["bride", "bridegroom"]
    relation: str = Field(min_length=1, max_length=80)
    family_name: str = Field(alias="familyName", min_length=1, max_length=80)
    members: list[RsvpMember] = Field(min_length=1, max_length=MAX_MEMBERS_PER_FAMILY)
    special_note: str = Field(default="", alias="specialNote", max_length=1000)


def save_rsvp(repo: EventRepository, event_id: str, body: RsvpSubmission) -> str:
    """Append one family, retrying revision conflicts without overwriting other RSVPs."""
    ids = [member.id for member in body.members]
    if len(set(ids)) != len(ids):
        raise AppError("Guest IDs must be unique.", status_code=422, code="validation_error")
    family_id = "f_" + ids[0][2:]
    family = Family(
        id=family_id,
        name=body.family_name.strip() or body.primary_name,
        members=[
            Member(
                id=m.id,
                name=m.name.strip(),
                age=m.age,
                uncertain=m.uncertain,
                wheelchair=m.wheelchair,
                relation=body.relation,
                familySide="bride" if body.side == "bride" else "groom",
                traits=["warm_preferred"] if m.warm_preferred else None,
                rsvpNote=body.special_note.strip() or None if index == 0 else None,
            )
            for index, m in enumerate(body.members)
        ],
    )
    for _ in range(5):
        stored = repo.get(event_id)
        if stored is None:
            raise NotFoundError("Event not found.")
        event = stored.event
        existing = {m.id for f in event.families for m in f.members}
        if set(ids).issubset(existing) and any(f.id == family_id for f in event.families):
            return ids[0]
        if existing.intersection(ids) or any(f.id == family_id for f in event.families):
            raise AppError("Guest ID already exists.", status_code=409, code="conflict")
        total = len(existing) + len(ids)
        if total > MAX_MEMBERS_PER_EVENT:
            raise LimitExceededError(
                "members_per_event", MAX_MEMBERS_PER_EVENT, total, "Event guest limit reached."
            )
        updated = event.model_copy(update={
            "families": [*event.families, family],
            "updated_at": dt.datetime.now(dt.UTC),
        })
        try:
            repo.save_inputs(updated, event.revision)
            return ids[0]
        except RevisionConflictError:
            continue
    raise RevisionConflictError(event.revision)
