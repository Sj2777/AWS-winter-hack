"""Plan generation and latest-plan endpoints (Phase 1 stubs)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import LatestPlanResponse, Plan, is_plan_stale
from app.domain.services.events import get_event_for_user
from app.plans.generator import PlanGenerator

router = APIRouter(prefix="/events/{event_id}/plans", tags=["plans"])


def get_plan_generator(request: Request) -> PlanGenerator:
    """Resolve the configured PlanGenerator from application state."""
    return request.app.state.plan_generator


PlanGeneratorDep = Annotated[PlanGenerator, Depends(get_plan_generator)]


@router.post("", response_model=Plan)
def generate_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    generator: PlanGeneratorDep,
) -> Plan:
    """Generate a seating plan (returns 501 plan_generation_unavailable in Phase 1)."""
    event = get_event_for_user(repo, user_id, event_id)
    return generator.generate({"eventId": event.id, "revision": event.revision})


@router.get("/latest", response_model=LatestPlanResponse)
def get_latest_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> LatestPlanResponse:
    """Return the latest plan for the event (always {plan: null} in Phase 1)."""
    event = get_event_for_user(repo, user_id, event_id)
    plan: Plan | None = getattr(request.app.state, "latest_plan", None)
    if plan is not None:
        plan = plan.model_copy(update={"stale": is_plan_stale(plan, event)})
    return LatestPlanResponse(plan=plan)
