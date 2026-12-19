"""Plan-specific phase transitions for the redesign workflow."""

from __future__ import annotations

import datetime as dt

from app.domain.models import Event, Phase
from app.repo.base import EventRepository, StoredEvent


def transition(
    repo: EventRepository,
    stored_event: StoredEvent,
    new_phase: Phase,
) -> Event:
    """Set a plan phase and bump the event revision."""
    event = stored_event.event
    updated = event.model_copy(
        update={
            "settings": event.settings.model_copy(update={"phase": new_phase}),
            "updated_at": dt.datetime.now(dt.UTC),
        }
    )
    return repo.save_inputs(updated, event.revision)
