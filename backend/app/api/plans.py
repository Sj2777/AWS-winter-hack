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


def _get_plans_store(request: Request) -> dict[tuple[str, str], Plan]:
    store: dict[tuple[str, str], Plan] | None = getattr(request.app.state, "latest_plans", None)
    if store is None:
        store = {}
        request.app.state.latest_plans = store
    return store


PlanGeneratorDep = Annotated[PlanGenerator, Depends(get_plan_generator)]


@router.post("", response_model=Plan)
def generate_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    generator: PlanGeneratorDep,
    request: Request,
) -> Plan:
    """Build the solver problem via get_event_problem, run CP-SAT, and persist the plan."""
    event = get_event_for_user(repo, user_id, event_id)
    settings = _get_app_settings(request)
    problem = get_event_problem(repo, user_id, event_id, settings)

    store = _get_plans_store(request)
    previous = store.get((user_id, event_id))
    next_version = (previous.version + 1) if previous is not None else 1

    problem["eventId"] = event.id
    problem["revision"] = event.revision
    problem["version"] = next_version

    plan = generator.generate(problem)
    store[(user_id, event_id)] = plan
    return plan


@router.get("/latest", response_model=LatestPlanResponse)
def get_latest_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> LatestPlanResponse:
    """Return the latest saved plan for the event, computing staleness against revision."""
    event = get_event_for_user(repo, user_id, event_id)
    store = _get_plans_store(request)
    plan: Plan | None = store.get((user_id, event_id)) or getattr(
        request.app.state, "latest_plan", None
    )
    if plan is not None and plan.event_id == event.id:
        plan = plan.model_copy(update={"stale": is_plan_stale(plan, event)})
    else:
        plan = None
    return LatestPlanResponse(plan=plan)
