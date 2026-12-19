"""Redesign plan generation, resolve, move, and publish endpoints."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Request, status
from pydantic import Field

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.config import Settings, get_settings
from app.domain.models import (
    ContractModel,
    Event,
    GuestId,
    LatestPlanResponse,
    Phase,
    Plan,
    ProblemInput,
    TableId,
)
from app.domain.services import phase as phase_service
from app.domain.services.problem_builder import (
    build_problem_input,
    validate_problem_input,
)
from app.errors import AppError, NotFoundError
from app.plans import cluster_solver, plan_ops
from app.plans.phase_access import transition
from app.repo.base import StoredEvent

router = APIRouter(prefix="/events/{event_id}", tags=["plans"])


class ResolvePlanRequest(ContractModel):
    release: list[GuestId] = Field(default_factory=list)
    pin_all: bool | None = Field(default=None, alias="pinAll")


class MovePlanRequest(ContractModel):
    guest_id: GuestId = Field(alias="guestId")
    table_id: TableId = Field(alias="tableId")


class MovePlanResponse(ContractModel):
    plan: Plan
    warnings: list[str]


def _get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def _owned_event(repo: EventRepoDep, user_id: str, event_id: str) -> StoredEvent:
    stored = repo.get(event_id)
    if stored is None or stored.owner_id != user_id:
        raise NotFoundError("Event not found.")
    return stored


def _require_plan_phase(event: Event, *allowed: Phase) -> None:
    try:
        phase_service.require_phase(event, *allowed)
    except AppError as exc:
        if exc.code == "phase_closed" and phase_service.effective_phase(
            event, dt.datetime.now(dt.UTC)
        ) is Phase.PUBLISHED:
            raise AppError(
                "phase_published",
                code="phase_closed",
                status_code=status.HTTP_409_CONFLICT,
            ) from None
        raise


def _stale_plan(plan: Plan, revision: int) -> Plan:
    return plan.model_copy(
        update={
            "stale": plan_ops.is_stale(
                plan.model_dump(mode="json", by_alias=True),
                revision,
            )
        }
    )


def _plan_from_solver(solved: dict) -> Plan:
    stats = solved.get("stats") or {}
    solved = {
        **solved,
        "stats": {
            key: stats[key]
            for key in ("status", "objective", "solveMs", "notes", "clusterSplits")
            if key in stats
        },
    }
    return Plan.model_validate(solved)


def _problem_for_event(
    event: Event,
    repo: EventRepoDep,
    settings: Settings,
) -> dict:
    result = build_problem_input(
        event,
        repo.list_guests(event.id),
        repo.list_clusters(event.id),
        seed=settings.solver_seed,
        time_limit_sec=settings.solver_time_limit_sec,
        senior_age=settings.senior_age,
    )
    problem = result.problem
    validate_problem_input(problem)
    ProblemInput.model_validate(problem)
    return problem


def _append_warnings(plan: Plan, warnings: list[dict]) -> Plan:
    notes = plan.stats.notes
    extra = " ".join(
        f"{warning.get('code', 'warning')}: {warning.get('message', '')}"
        for warning in warnings
    )
    return plan.model_copy(
        update={
            "stats": plan.stats.model_copy(
                update={"notes": f"{notes} {extra}".strip()}
            )
        }
    )


@router.post("/plans", response_model=Plan)
def generate_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> Plan:
    """Generate a plan from the redesign problem input."""
    stored = _owned_event(repo, user_id, event_id)
    event = stored.event
    _require_plan_phase(event, Phase.FROZEN, Phase.PLANNED)
    settings = _get_app_settings(request)
    previous = repo.get_latest_plan(event_id)
    next_version = (previous.version + 1) if previous is not None else 1

    result = build_problem_input(
        event,
        repo.list_guests(event.id),
        repo.list_clusters(event.id),
        seed=settings.solver_seed,
        time_limit_sec=settings.solver_time_limit_sec,
        senior_age=settings.senior_age,
    )
    problem = result.problem
    problem["version"] = next_version
    validate_problem_input(problem)
    ProblemInput.model_validate(problem)
    solved = cluster_solver.solve_problem(problem)
    plan = _append_warnings(_plan_from_solver(solved), result.warnings)

    if phase_service.effective_phase(event, dt.datetime.now(dt.UTC)) is Phase.FROZEN:
        event = transition(repo, stored, Phase.PLANNED)
    plan = plan.model_copy(
        update={
            "based_on_revision": event.revision,
            "stale": False,
        }
    )
    repo.save_plan(event_id, plan)
    return plan


@router.get("/plans/latest", response_model=LatestPlanResponse)
def get_latest_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> LatestPlanResponse:
    """Return the latest plan and its current staleness."""
    stored = _owned_event(repo, user_id, event_id)
    plan = repo.get_latest_plan(event_id)
    if plan is not None:
        plan = _stale_plan(plan, stored.event.revision)
    return LatestPlanResponse(plan=plan)


@router.post("/plans/resolve", response_model=Plan)
def resolve_plan(
    event_id: EventIdPath,
    body: ResolvePlanRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> Plan:
    """Resolve from the published plan, preserving published assignments."""
    stored = _owned_event(repo, user_id, event_id)
    event = stored.event
    _require_plan_phase(event, Phase.PLANNED, Phase.PUBLISHED)
    published = repo.get_published_plan(event_id)
    if published is None:
        raise AppError(
            "not_published",
            code="not_found",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    settings = _get_app_settings(request)
    problem = _problem_for_event(event, repo, settings)
    release = list(body.release)
    if body.pin_all is False:
        release.extend(
            assignment.member_id
            for assignment in published.assignments
        )
    solved = plan_ops.resolve_plan(
        problem,
        published.model_dump(mode="json", by_alias=True),
        release=release,
    )
    plan = _plan_from_solver(solved).model_copy(
        update={
            "based_on_revision": event.revision,
            "stale": False,
        }
    )
    repo.save_plan(event_id, plan)
    return plan


@router.post("/plan/move", response_model=MovePlanResponse)
def move_plan(
    event_id: EventIdPath,
    body: MovePlanRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> MovePlanResponse:
    """Apply a manual move to the latest plan."""
    stored = _owned_event(repo, user_id, event_id)
    event = stored.event
    _require_plan_phase(event, Phase.PLANNED, Phase.PUBLISHED)
    latest = repo.get_latest_plan(event_id)
    if latest is None:
        raise AppError(
            "not_published",
            code="not_found",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    settings = _get_app_settings(request)
    problem = _problem_for_event(event, repo, settings)
    try:
        moved, warnings = plan_ops.apply_move(
            latest.model_dump(mode="json", by_alias=True),
            problem,
            body.guest_id,
            body.table_id,
        )
    except plan_ops.UnknownGuest as exc:
        raise AppError(str(exc), code="not_found", status_code=status.HTTP_404_NOT_FOUND) from None
    except plan_ops.UnknownTable as exc:
        raise AppError(
            str(exc),
            code="validation_error",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from None
    except plan_ops.NoSeatAvailable:
        raise AppError(
            "no seat available",
            code="conflict",
            status_code=status.HTTP_409_CONFLICT,
        ) from None

    plan = _stale_plan(Plan.model_validate(moved), event.revision)
    repo.save_plan(event_id, plan)
    return MovePlanResponse(plan=plan, warnings=warnings)


@router.post("/publish", response_model=Plan)
def publish_plan(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
) -> Plan:
    """Publish the latest plan, refusing stale or missing plans."""
    stored = _owned_event(repo, user_id, event_id)
    event = stored.event
    _require_plan_phase(event, Phase.PLANNED, Phase.PUBLISHED)
    latest = repo.get_latest_plan(event_id)
    try:
        plan_ops.check_publishable(
            latest.model_dump(mode="json", by_alias=True) if latest is not None else None,
            event.revision,
        )
    except plan_ops.PlanMissing:
        raise AppError(
            "not_published",
            code="not_found",
            status_code=status.HTTP_404_NOT_FOUND,
        ) from None
    except plan_ops.PlanStale:
        raise AppError(
            "stale",
            code="revision_conflict",
            status_code=status.HTTP_409_CONFLICT,
        ) from None

    if phase_service.effective_phase(event, dt.datetime.now(dt.UTC)) is not Phase.PUBLISHED:
        event = transition(repo, stored, Phase.PUBLISHED)
    plan = latest.model_copy(
        update={
            "based_on_revision": event.revision,
            "stale": False,
        }
    )
    repo.save_plan(event_id, plan)
    repo.save_published_plan(event_id, plan)
    return plan
