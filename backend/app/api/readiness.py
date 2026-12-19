"""Readiness summary endpoint."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Request

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.config import Settings, get_settings
from app.domain.models import Phase, Readiness
from app.domain.services import phase as phase_service
from app.domain.services import readiness as readiness_service
from app.domain.services.problem_builder import build_problem_input
from app.errors import NotFoundError

router = APIRouter(tags=["readiness"])


@router.get("/events/{event_id}/readiness", response_model=Readiness)
def get_readiness(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> Readiness:
    """Return advisory readiness for the event (cluster-aware)."""
    stored = repo.get(event_id)
    if stored is None or stored.owner_id != user_id:
        raise NotFoundError("Event not found.")

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    event = stored.event
    guests = repo.list_guests(event_id)
    result = build_problem_input(
        event,
        guests,
        repo.list_clusters(event_id),
        senior_age=settings.senior_age,
        seed=settings.solver_seed,
        time_limit_sec=settings.solver_time_limit_sec,
    )
    deadline_passed = (
        event.settings.phase is Phase.COLLECTING
        and phase_service.effective_phase(event, dt.datetime.now(dt.UTC))
        is not Phase.COLLECTING
    )
    readiness = readiness_service.compute_readiness_clusters(
        result.problem,
        pending_count=sum(guest.status == "pending" for guest in guests),
        open_disputes=len(repo.list_disputes(event_id, status="open")),
        unclaimed_count=sum(
            guest.status in {"invited", "approved"} and guest.claimed_at is None
            for guest in guests
        ),
        expected_guests=event.settings.expected_guests,
        deadline_passed_not_frozen=deadline_passed,
        latest_plan=repo.get_latest_plan(event_id),
        contract_only=True,
    )
    return readiness.model_copy(update={"revision": event.revision})