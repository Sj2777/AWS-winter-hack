"""Plan generation and latest-plan endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.config import Settings, get_settings
from app.domain.models import LatestPlanResponse, Plan, is_plan_stale
from app.domain.services.events import get_event_for_user
from app.domain.services.problem_builder import get_event_problem
from app.plans.generator import PlanGenerator

router = APIRouter(prefix="/events/{event_id}/plans", tags=["plans"])


def get_plan_generator(request: Request) -> PlanGenerator:
    """Resolve the configured PlanGenerator from application state."""
    return request.app.state.plan_generator


def _get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


PlanGeneratorDep = Annotated[PlanGenerator, Depends(get_plan_generator)]


@router.post("", response_model=Plan)
def generate_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    generator: PlanGeneratorDep,
    request: Request,
) -> Plan:
    """Build the solver problem, run the configured PlanGenerator, and persist the plan."""
    event = get_event_for_user(repo, user_id, event_id)
    settings = _get_app_settings(request)
    problem = get_event_problem(repo, user_id, event_id, settings)

    previous = repo.get_latest_plan(event_id)
    next_version = (previous.version + 1) if previous is not None else 1

    problem["eventId"] = event.id
    problem["revision"] = event.revision
    problem["version"] = next_version

    plan = generator.generate(problem)
    repo.save_plan(event_id, plan)
    return plan


@router.get("/latest", response_model=LatestPlanResponse)
def get_latest_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> LatestPlanResponse:
    """Return the latest persisted plan for the event, computing staleness against revision."""
    event = get_event_for_user(repo, user_id, event_id)
    plan = repo.get_latest_plan(event_id)
    if plan is not None:
        plan = plan.model_copy(update={"stale": is_plan_stale(plan, event)})
    return LatestPlanResponse(plan=plan)
