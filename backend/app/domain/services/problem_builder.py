"""Solver problem builder service (Phase 2 hand-off seam)."""

from __future__ import annotations

from typing import Any

from app.config import Settings
from app.domain.models import (
    Event,
    ProblemParams,
    ProblemSettings,
    ProblemTable,
)
from app.domain.models import LegacyProblemInput as ProblemInput
from app.domain.services.events import get_event_for_user
from app.repo.base import EventRepository


def build_problem(event: Event, settings: Settings | None = None) -> dict[str, Any]:
    """Convert a stored Event into the solver ProblemInput JSON dictionary."""
    senior_age = settings.senior_age if settings is not None else 60
    time_limit_sec = settings.solver_time_limit_sec if settings is not None else 15
    seed = settings.solver_seed if settings is not None else 42

    problem = ProblemInput(
        families=event.families,
        constraints=event.constraints,
        tables=[
            ProblemTable(
                id=table.id,
                seats=table.seats,
                tags=table.tags,
                position=table.position,
            )
            for table in event.tables
        ],
        settings=ProblemSettings(seniorAge=senior_age),
        params=ProblemParams(timeLimitSec=time_limit_sec, seed=seed),
    )
    return problem.model_dump(mode="json", by_alias=True, exclude_unset=True)


def get_event_problem(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Verify event ownership and build the solver problem input."""
    event = get_event_for_user(repo, user_id, event_id)
    return build_problem(event, settings=settings)
