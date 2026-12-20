"""Event phase state machine and lazy deadline evaluation."""

from __future__ import annotations

import datetime as dt

from app.domain.models import Event, Phase
from app.errors import AppError, RequestFieldValidationError
from app.repo.base import EventRepository


def effective_phase(event: Event, now: dt.datetime) -> Phase:
    """Return the effective phase, applying a collecting deadline lazily."""
    phase = event.settings.phase
    deadline = event.settings.deadline
    if phase is not Phase.COLLECTING or deadline is None:
        return phase
    current = now if now.tzinfo is not None else now.replace(tzinfo=dt.UTC)
    deadline_aware = deadline if deadline.tzinfo is not None else deadline.replace(tzinfo=dt.UTC)
    return Phase.FROZEN if current >= deadline_aware else phase


def require_phase(event: Event, *allowed: Phase, now: dt.datetime | None = None) -> None:
    """Raise phase_closed when the event's effective phase is not allowed."""
    current = effective_phase(event, now or dt.datetime.now(dt.UTC))
    if current not in allowed:
        raise AppError(
            f"This action is not available while the event is {current.value}.",
            code="phase_closed",
            status_code=409,
            details={"phase": current.value},
        )


def change_phase(
    repo: EventRepository,
    event: Event,
    action: str,
    deadline: dt.datetime | None = None,
    *,
    now: dt.datetime | None = None,
) -> Event:
    """Apply open/freeze/reopen and bump the event revision."""
    current_time = now or dt.datetime.now(dt.UTC)
    current = effective_phase(event, current_time)
    new_phase: Phase
    new_deadline = event.settings.deadline

    if action == "open":
        if current is not Phase.DRAFT:
            raise _invalid_transition(current, action)
        if not event.tables or not repo.list_guests(event.id):
            raise RequestFieldValidationError(
                "action", "Opening needs at least one table and one guest."
            )
        new_phase = Phase.COLLECTING
        if deadline is not None:
            due = deadline if deadline.tzinfo is not None else deadline.replace(tzinfo=dt.UTC)
            current_aware = (
                current_time
                if current_time.tzinfo is not None
                else current_time.replace(tzinfo=dt.UTC)
            )
            if due <= current_aware:
                raise RequestFieldValidationError("deadline", "Deadline must be in the future.")
            new_deadline = deadline
    elif action == "freeze":
        if current is not Phase.COLLECTING:
            raise _invalid_transition(current, action)
        new_phase = Phase.FROZEN
    elif action == "reopen":
        if current is not Phase.FROZEN:
            raise _invalid_transition(current, action)
        if deadline is not None:
            due = deadline if deadline.tzinfo is not None else deadline.replace(tzinfo=dt.UTC)
            current_aware = (
                current_time
                if current_time.tzinfo is not None
                else current_time.replace(tzinfo=dt.UTC)
            )
            if due <= current_aware:
                raise RequestFieldValidationError("deadline", "Deadline must be in the future.")
            new_deadline = deadline
        elif event.settings.deadline is not None:
            due = event.settings.deadline
            due = due if due.tzinfo is not None else due.replace(tzinfo=dt.UTC)
            current_aware = (
                current_time
                if current_time.tzinfo is not None
                else current_time.replace(tzinfo=dt.UTC)
            )
            if due <= current_aware:
                # A past deadline caused the automatic freeze. Reopening without
                # entering another deadline means responses stay open indefinitely.
                new_deadline = None
        new_phase = Phase.COLLECTING
    else:
        raise RequestFieldValidationError("action", "Action must be open, freeze, or reopen.")

    updated = event.model_copy(
        update={
            "settings": event.settings.model_copy(
                update={"phase": new_phase, "deadline": new_deadline}
            ),
            "updated_at": current_time,
        }
    )
    saved = repo.save_inputs(updated, event.revision)
    if new_phase is not Phase.COLLECTING:
        stamp = current_time.isoformat().replace("+00:00", "Z")
        for invite in repo.list_invites(event.id, status="pending"):
            repo.update_invite(event.id, invite.id, {"status": "cancelled", "respondedAt": stamp})
    return saved


def _invalid_transition(current: Phase, action: str) -> AppError:
    return AppError(
        f"Cannot {action} an event while it is {current.value}.",
        code="phase_transition_invalid",
        status_code=409,
        details={"phase": current.value, "action": action},
    )
