"""Shared contract tests run against both InMemoryEventRepository and DynamoDBEventRepository."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from app.domain.models import (
    Blueprint,
    Constraint,
    Event,
    Family,
    Member,
    Position,
    Settings,
    Table,
)
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
from app.repo.base import EventRepository
from app.repo.dynamodb import DynamoDBEventRepository
from app.repo.memory import InMemoryEventRepository
from moto import mock_aws

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "examples"
TABLE_NAME = "shaadi-contract-test-events"


@pytest.fixture(params=["memory", "dynamodb"])
def repo(request: pytest.FixtureRequest) -> Iterator[EventRepository]:
    if request.param == "memory":
        yield InMemoryEventRepository()
        return

    with mock_aws():
        client = boto3.client("dynamodb", region_name="ap-south-1")
        client.create_table(
            TableName=TABLE_NAME,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
        )
        yield DynamoDBEventRepository(TABLE_NAME, client=client)


def _make_event(
    event_id: str = "e_123456",
    name: str = "Sharma–Verma Wedding",
    date: dt.date | None = dt.date(2027, 1, 24),
    revision: int = 0,
    updated_at: dt.datetime | None = None,
) -> Event:
    now = updated_at or dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    return Event(
        id=event_id,
        name=name,
        date=date,
        revision=revision,
        createdAt=now,
        updatedAt=now,
        settings=Settings(expectedGuests=100, defaultSeatsPerTable=10),
        tables=[
            Table(
                id="t_111111",
                label="Table 1",
                seats=10,
                tags=["warm"],
                position=Position(x=0.31, y=0.22),
            ),
            Table(id="t_222222", label="Table 2", seats=8, tags=[]),
        ],
        blueprint=None,
        families=[
            Family(
                id="f_111111",
                name="शर्मा परिवार",
                members=[
                    Member(
                        id="m_111111",
                        name="रमेश शर्मा",
                        age=72,
                        uncertain=True,
                        wheelchair=False,
                    )
                ],
            )
        ],
        constraints=[],
    )


def _make_worst_case_event() -> Event:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    name_80 = "अ" * 80  # 80 non-Latin chars (240 UTF-8 bytes)
    label_40 = "त" * 40  # 40 non-Latin chars (120 UTF-8 bytes)

    tables = [
        Table(
            id=f"t_{i:06d}",
            label=label_40,
            seats=10,
            tags=["warm", "accessible"],
            position=Position(x=0.123456, y=0.654321),
        )
        for i in range(300)
    ]

    families = [
        Family(
            id=f"f_{i:06d}",
            name=name_80,
            members=[
                Member(
                    id=f"m_{i:06d}",
                    name=name_80,
                    age=45,
                    uncertain=True,
                    wheelchair=True,
                )
            ],
        )
        for i in range(1000)
    ]
    constraints = [
        Constraint(
            id=f"c_{i:06d}",
            type="keep_apart",
            memberIds=[f"m_{i * 2:06d}", f"m_{i * 2 + 1:06d}"],
        )
        for i in range(200)
    ]

    return Event(
        id="e_999999",
        name=name_80,
        date=dt.date(2027, 1, 24),
        revision=0,
        createdAt=now,
        updatedAt=now,
        settings=Settings(expectedGuests=1000, defaultSeatsPerTable=10),
        tables=tables,
        blueprint=Blueprint(
            key="blueprints/e_999999/hall.png",
            filename="hall.png",
            contentType="image/png",
        ),
        families=families,
        constraints=constraints,
    )


def test_create_get_and_list_isolation(repo: EventRepository) -> None:
    ev1 = _make_event(
        event_id="e_111111",
        name="Event One",
        updated_at=dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC),
    )
    ev2 = _make_event(
        event_id="e_222222",
        name="Event Two",
        date=None,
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
    assert stored.event.families[0].name == "शर्मा परिवार"
    assert stored.event.tables[0].position == Position(x=0.31, y=0.22)
    assert stored.event.tables[1].position is None

    summaries_a = repo.list_by_user("user-a")
    assert [s.id for s in summaries_a] == ["e_222222", "e_111111"]
    assert summaries_a[0].date is None
    assert summaries_a[0].member_count == 1
    assert summaries_a[0].table_count == 2

    summaries_b = repo.list_by_user("user-b")
    assert [s.id for s in summaries_b] == ["e_333333"]


def test_save_inputs_revision_conflict_and_missing(repo: EventRepository) -> None:
    ev = _make_event(revision=0)
    repo.create("user-a", ev)

    new_time = dt.datetime(2026, 12, 22, 12, 0, 0, tzinfo=dt.UTC)
    modified = ev.model_copy(
        update={
            "updated_at": new_time,
            "tables": [Table(id="t_333333", label="Only Table", seats=12, tags=[])],
        }
    )
    saved = repo.save_inputs(modified, expected_revision=0)
    assert saved.revision == 1
    assert len(saved.tables) == 1

    # Summary stayed in sync
    summaries = repo.list_by_user("user-a")
    assert summaries[0].table_count == 1
    assert summaries[0].updated_at == new_time

    # Stale revision fails with current_revision=1
    with pytest.raises(RevisionConflictError) as exc_info:
        repo.save_inputs(modified, expected_revision=0)
    assert exc_info.value.current_revision == 1

    # Missing event raises NotFoundError
    missing = _make_event(event_id="e_missing1")
    with pytest.raises(NotFoundError):
        repo.save_inputs(missing, expected_revision=0)


def test_metadata_and_blueprint_updates_preserve_revision(repo: EventRepository) -> None:
    ev = _make_event(revision=3)
    repo.create("user-a", ev)

    t1 = dt.datetime(2026, 12, 23, 8, 0, 0, tzinfo=dt.UTC)
    patched = repo.update_metadata(
        ev.id,
        name="Renamed Wedding",
        date=None,
        updated_at=t1,
    )
    assert patched.revision == 3
    assert patched.name == "Renamed Wedding"
    assert patched.date is None
    assert patched.updated_at == t1

    t2 = dt.datetime(2026, 12, 23, 9, 0, 0, tzinfo=dt.UTC)
    bp = Blueprint(key=f"blueprints/{ev.id}/hall.png", filename="hall.png", contentType="image/png")
    with_bp = repo.set_blueprint(ev.id, bp, updated_at=t2)
    assert with_bp.revision == 3
    assert with_bp.blueprint == bp
    assert with_bp.name == "Renamed Wedding"

    t3 = dt.datetime(2026, 12, 23, 10, 0, 0, tzinfo=dt.UTC)
    cleared_bp = repo.set_blueprint(ev.id, None, updated_at=t3)
    assert cleared_bp.revision == 3
    assert cleared_bp.blueprint is None

    # Summary stayed in sync
    summaries = repo.list_by_user("user-a")
    assert summaries[0].name == "Renamed Wedding"
    assert summaries[0].date is None
    assert summaries[0].updated_at == t3

    with pytest.raises(NotFoundError):
        repo.update_metadata("e_missing1", name="Nope", updated_at=t3)
    with pytest.raises(NotFoundError):
        repo.set_blueprint("e_missing1", None, updated_at=t3)


def test_delete_removes_inputs_and_summary(repo: EventRepository) -> None:
    ev = _make_event()
    repo.create("user-a", ev)

    assert repo.delete(ev.id) is True
    assert repo.get(ev.id) is None
    assert repo.list_by_user("user-a") == []
    assert repo.delete(ev.id) is False


def test_round_trip_event_full_example(repo: EventRepository) -> None:
    raw = json.loads((EXAMPLES_DIR / "event-full.json").read_text(encoding="utf-8"))
    ev = Event.model_validate(raw)

    repo.create("user-a", ev)
    stored = repo.get(ev.id)
    assert stored is not None
    assert stored.event.model_dump(mode="json", by_alias=True) == raw


def test_oversize_worst_case_raises_limit_exceeded(repo: EventRepository) -> None:
    worst_case = _make_worst_case_event()
    with pytest.raises(LimitExceededError) as exc_info:
        repo.create("user-a", worst_case)
    assert exc_info.value.details["limit"] == "event_item_bytes"
    assert exc_info.value.details["actual"] > exc_info.value.details["max"]


def test_dynamodb_list_by_user_pagination() -> None:
    with mock_aws():
        client = boto3.client("dynamodb", region_name="ap-south-1")
        client.create_table(
            TableName=TABLE_NAME,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
        )
        ddb_repo = DynamoDBEventRepository(TABLE_NAME, client=client)

        for idx in range(5):
            ev = _make_event(
                event_id=f"e_page{idx:04d}",
                name=f"Event {idx}",
                updated_at=dt.datetime(2026, 12, 20, 10, idx, 0, tzinfo=dt.UTC),
            )
            ddb_repo.create("user-paginated", ev)

        original_query = client.query
        query_calls = 0

        def paged_query(**kwargs: object) -> dict[str, object]:
            nonlocal query_calls
            query_calls += 1
            kwargs["Limit"] = 2
            return original_query(**kwargs)

        client.query = paged_query  # type: ignore[method-assign]
        summaries = ddb_repo.list_by_user("user-paginated")

        assert query_calls >= 3
        assert [s.id for s in summaries] == [
            "e_page0004",
            "e_page0003",
            "e_page0002",
            "e_page0001",
            "e_page0000",
        ]


def test_save_inputs_does_not_undo_concurrent_metadata_or_blueprint(
    repo: EventRepository,
) -> None:
    ev = _make_event(name="Original Name", date=dt.date(2027, 1, 24), revision=0)
    repo.create("user-a", ev)

    # Setup/guests reads a copy BEFORE attach/rename
    stale_read = repo.get(ev.id)
    assert stale_read is not None

    # Concurrent rename + date clear + blueprint attach (none bump revision)
    t1 = dt.datetime(2026, 12, 24, 10, 0, 0, tzinfo=dt.UTC)
    bp = Blueprint(key=f"blueprints/{ev.id}/hall.png", filename="hall.png", contentType="image/png")
    repo.update_metadata(ev.id, name="Concurrent Rename", date=None, updated_at=t1)
    repo.set_blueprint(ev.id, bp, updated_at=t1)

    # Setup/guests saves from the stale copy (revision is still 0)
    t2 = dt.datetime(2026, 12, 24, 10, 5, 0, tzinfo=dt.UTC)
    updated_inputs = stale_read.event.model_copy(
        update={
            "tables": [Table(id="t_999999", label="New Table", seats=12, tags=["warm"])],
            "updated_at": t2,
        }
    )
    saved = repo.save_inputs(updated_inputs, expected_revision=0)

    assert saved.revision == 1
    assert len(saved.tables) == 1 and saved.tables[0].id == "t_999999"
    assert saved.name == "Concurrent Rename"
    assert saved.date is None
    assert saved.blueprint == bp

    summaries = repo.list_by_user("user-a")
    assert summaries[0].name == "Concurrent Rename"
    assert summaries[0].date is None
    assert summaries[0].table_count == 1


def test_metadata_and_blueprint_do_not_overwrite_concurrent_save_inputs(
    repo: EventRepository,
) -> None:
    ev = _make_event(name="Initial Name", revision=0)
    repo.create("user-a", ev)

    # Concurrent setup/guests save bumps revision 0 -> 1 and changes tables
    t1 = dt.datetime(2026, 12, 24, 11, 0, 0, tzinfo=dt.UTC)
    modified = ev.model_copy(
        update={
            "tables": [Table(id="t_888888", label="Updated Table", seats=6, tags=[])],
            "updated_at": t1,
        }
    )
    repo.save_inputs(modified, expected_revision=0)

    # Metadata/blueprint updates only touch their own attributes
    t2 = dt.datetime(2026, 12, 24, 11, 5, 0, tzinfo=dt.UTC)
    bp = Blueprint(key=f"blueprints/{ev.id}/hall.png", filename="hall.png", contentType="image/png")
    repo.update_metadata(ev.id, name="Renamed Later", updated_at=t2)
    after = repo.set_blueprint(ev.id, bp, updated_at=t2)

    assert after.revision == 1
    assert len(after.tables) == 1 and after.tables[0].id == "t_888888"
    assert after.name == "Renamed Later"
    assert after.blueprint == bp

    # Detach also preserves tables and revision
    after_detach = repo.set_blueprint(ev.id, None, updated_at=t2)
    assert after_detach.revision == 1
    assert len(after_detach.tables) == 1 and after_detach.tables[0].id == "t_888888"
    assert after_detach.blueprint is None
