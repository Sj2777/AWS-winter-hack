"""Frozen phase service interface for Step 0."""

import datetime as dt

from app.domain.models import Event, Phase


def effective_phase(event: Event, now: dt.datetime) -> Phase:
    raise NotImplementedError


def require_phase(event: Event, *allowed: Phase) -> None:
    raise NotImplementedError
