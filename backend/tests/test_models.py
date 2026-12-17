"""Tests for domain Pydantic models and contract example round-tripping."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.domain.models import Event, EventSummary, Table
from pydantic import TypeAdapter, ValidationError

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "examples"


@pytest.mark.parametrize("filename", ["event.json", "event-full.json"])
def test_event_examples_round_trip(filename: str) -> None:
    raw = json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8"))
    model = Event.model_validate(raw)
    serialized = model.model_dump(mode="json", by_alias=True)

    assert serialized == raw


def test_events_list_example_round_trip() -> None:
    raw = json.loads((EXAMPLES_DIR / "events-list.json").read_text(encoding="utf-8"))
    adapter = TypeAdapter(list[EventSummary])
    models = adapter.validate_python(raw)
    serialized = adapter.dump_python(models, mode="json", by_alias=True)

    assert serialized == raw


def test_model_rejects_invalid_id_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        Table.model_validate(
            {
                "id": "bad_123",
                "label": "Table 1",
                "seats": 10,
                "tags": [],
            }
        )

    with pytest.raises(ValidationError):
        Table.model_validate(
            {
                "id": "t_123456",
                "label": "Table 1",
                "seats": 10,
                "tags": ["warm", "warm"],
            }
        )

    with pytest.raises(ValidationError):
        Table.model_validate(
            {
                "id": "t_123456",
                "label": "Table 1",
                "seats": 10,
                "tags": [],
                "unknownField": 123,
            }
        )
