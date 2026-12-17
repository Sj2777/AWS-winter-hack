"""Domain service for Step 1 (setup) saves and If-Match parsing."""

from __future__ import annotations

import datetime as dt
import re

from app.domain.models import Event, SaveSetupRequest
from app.domain.services.events import get_event_for_user
from app.errors import (
    PreconditionRequiredError,
    RequestFieldValidationError,
    RevisionConflictError,
)
from app.repo.base import EventRepository

_IF_MATCH_RE = re.compile(r"^[0-9]+$")


def parse_if_match(if_match: str | None) -> int:
    """Parse If-Match header per contract (428 if missing, 422 if malformed)."""
    if if_match is None:
        raise PreconditionRequiredError()
    if not _IF_MATCH_RE.fullmatch(if_match):
        raise RequestFieldValidationError(
            "If-Match",
            "If-Match must be a decimal integer string.",
        )
    return int(if_match)


def save_setup(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    body: SaveSetupRequest,
    if_match: str | None,
) -> Event:
    """Replace event settings and tables if owned by user_id and If-Match matches."""
    event = get_event_for_user(repo, user_id, event_id)
    expected_revision = parse_if_match(if_match)
    if event.revision != expected_revision:
        raise RevisionConflictError(current_revision=event.revision)

    updated = event.model_copy(
        update={
            "settings": body.settings,
            "tables": body.tables,
            "updated_at": dt.datetime.now(dt.UTC).replace(microsecond=0),
        }
    )
    return repo.save_inputs(updated, expected_revision)
