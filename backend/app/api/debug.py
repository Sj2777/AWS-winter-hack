"""Debug-only routes (mounted only when DEBUG_ROUTES=true)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.config import Settings
from app.domain.models import LegacyProblemInput as ProblemInput
from app.domain.services import problem_builder

router = APIRouter(prefix="/events/{event_id}/debug", tags=["debug"])


@router.get("/problem", response_model=ProblemInput, response_model_exclude_unset=True)
def get_problem_debug(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    request: Request,
) -> dict[str, Any]:
    """Return the solver problem input for the event (DEBUG_ROUTES=true only)."""
    settings: Settings = request.app.state.settings
    return problem_builder.get_event_problem(repo, user_id, event_id, settings)
