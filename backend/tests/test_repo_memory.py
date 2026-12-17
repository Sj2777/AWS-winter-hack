"""Tests for InMemoryEventRepository."""

from __future__ import annotations

import datetime as dt

import pytest
from app.domain.models import Event, Family, Member, Settings, Table
from app.errors import NotFoundError, RevisionConflictError
from app.repo.memory import InMemoryEventRepository


def _make_event(
    event_id: str = "e_123456",
    name: str = "Test Wedding",
    revision: int = 0,
    updated_at: dt.datetime | None = None,
) -> Event:
    now = updated_at or dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    return Event(
        id=event_id,
        name=name,
        date=None,
        revision=revision,
        createdAt=now,
        updatedAt=now,
        settings=Settings(expectedGuests=100, defaultSeatsPerTable=10),
        tables=[
            Table(id="t_111111", label="Table 1", seats=10, tags=["warm"]),
        ],
        blueprint=None,
        families=[
            Family(
                id="f_111111",
                name="Sharma",
                members=[
                    Member(
                        id="m_111111",
                        name="Ramesh Sharma",
                        age=72,
                        uncertain=False,
                        wheelchair=False,
                    )
                ],
            )
        ],
        constraints=[],
    )


def test_create_get_and_list_by_user() -> None:
    repo = InMemoryEventRepository()
    ev1 = _make_event(
        event_id="e_111111",
        name="Event One",
        updated_at=dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC),
    )
    ev2 = _make_event(
        event_id="e_222222",
        name="Event Two",
        updated_at=dt.datetime(2026, 12, 21, 10, 0, 0, tzinfo=dt.UTC),
    )
    ev_other = _make_event(event_id="e_333333", name="Other User Event")

    repo.create("user-a", ev1)
    repo.create("user-a", ev2)
    repo.create("user-b", ev_other)

    stored = repo.get("e_111111")
    assert stored is not None
    assert stored.owner_id == "user-a"
    assert stored.event.name == "Event One"

    summaries_a = repo.list_by_user("user-a")
    assert [s.id for s in summaries_a] == ["e_222222", "e_111111"]
    assert summaries_a[0].member_count == 1
    assert summaries_a[0].table_count == 1

    summaries_b = repo.list_by_user("user-b")
    assert [s.id for s in summaries_b] == ["e_333333"]


def test_save_inputs_increments_revision_and_rejects_stale() -> None:
    repo = InMemoryEventRepository()
    ev = _make_event(revision=0)
    repo.create("user-a", ev)

    modified = ev.model_copy(
        update={"tables": [Table(id="t_222222", label="Updated Table", seats=8, tags=[])]}
    )
    saved = repo.save_inputs(modified, expected_revision=0)
    assert saved.revision == 1
    assert saved.tables[0].label == "Updated Table"

    with pytest.raises(RevisionConflictError) as exc_info:
        repo.save_inputs(modified, expected_revision=0)
    assert exc_info.value.current_revision == 1


def test_save_inputs_missing_event_raises_not_found() -> None:
    repo = InMemoryEventRepository()
    ev = _make_event(event_id="e_missing1")

    with pytest.raises(NotFoundError):
        repo.save_inputs(ev, expected_revision=0)


def test_delete_removes_event() -> None:
    repo = InMemoryEventRepository()
    ev = _make_event()
    repo.create("user-a", ev)

    assert repo.delete(ev.id) is True
    assert repo.get(ev.id) is None
    assert repo.list_by_user("user-a") == []
    assert repo.delete(ev.id) is False


def test_stored_objects_are_isolated_from_caller_mutation() -> None:
    repo = InMemoryEventRepository()
    ev = _make_event()
    created = repo.create("user-a", ev)

    # Mutate both original input and returned object
    ev.tables[0].label = "Mutated Input"
    created.families[0].members[0].name = "Mutated Output"

    fetched = repo.get(ev.id)
    assert fetched is not None
    assert fetched.event.tables[0].label == "Table 1"
    assert fetched.event.families[0].members[0].name == "Ramesh Sharma"

    # Mutating fetched object also does not affect stored state
    fetched.event.tables.clear()
    refetched = repo.get(ev.id)
    assert refetched is not None
    assert len(refetched.event.tables) == 1
