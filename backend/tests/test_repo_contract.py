"""Shared contract tests run against both InMemoryEventRepository and DynamoDBEventRepository."""

from __future__ import annotations

import datetime as dt
import json
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boto3
import pytest
from app.config import Settings as AppSettings
from app.domain.models import (
    Blueprint,
    Cluster,
    ClusterNeeds,
    Constraint,
    Dispute,
    Event,
    Family,
    Guest,
    Invite,
    Member,
    Phase,
    Plan,
    PlanStats,
    Position,
    Settings,
    Table,
)
from app.domain.services.seed_redesign import DEMO_CLUSTER_ID, DEMO_EVENT_ID
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
from app.main import create_app
from app.repo.base import ConditionFailed, EventRepository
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
    expected = {
        **raw,
        "settings": {
            "bufferSeats": 0,
            "sponsorLimit": 2,
            "maxClusterSize": 12,
            "deadline": None,
            "phase": "draft",
            **raw["settings"],
        },
    }
    assert stored.event.model_dump(mode="json", by_alias=True) == expected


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


def _make_guest(
    guest_id: str,
    name: str = "Guest",
    age: int = 30,
    *,
    claimed_at: dt.datetime | None = None,
    cluster_id: str | None = None,
    cluster_joined_at: dt.datetime | None = None,
) -> Guest:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    return Guest(
        id=guest_id,
        name=name,
        age=age,
        source="csv",
        status="invited",
        claimedAt=claimed_at,
        clusterId=cluster_id,
        clusterJoinedAt=cluster_joined_at,
        createdAt=now,
        updatedAt=now,
    )


def _make_cluster(
    cluster_id: str,
    owner_id: str,
    name: str = "Sharma Family",
    *,
    closed: bool = False,
    version: int = 1,
) -> Cluster:
    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    return Cluster(
        id=cluster_id,
        name=name,
        ownerId=owner_id,
        needs=ClusterNeeds(wheelchair=False, elders=False, kids=False),
        closed=closed,
        pinnedTableId=None,
        version=version,
        createdAt=now,
    )


def _make_event_with_cap(event_id: str = "e_123456", max_cluster_size: int = 12) -> Event:
    ev = _make_event(event_id=event_id, revision=2)
    return ev.model_copy(
        update={
            "settings": ev.settings.model_copy(
                update={"max_cluster_size": max_cluster_size, "phase": Phase.COLLECTING}
            )
        }
    )


def test_guests_crud_batching_and_revision_unchanged(repo: EventRepository) -> None:
    ev = _make_event_with_cap()
    repo.create("user-a", ev)

    guests = [_make_guest(f"g_{i:012x}", name=f"Guest {i}") for i in range(60)]
    repo.put_guests(ev.id, [])
    repo.put_guests(ev.id, guests)

    listed = repo.list_guests(ev.id)
    assert len(listed) == 60
    assert listed[0].id == "g_000000000000"

    now = dt.datetime(2026, 12, 21, 10, 0, 0, tzinfo=dt.UTC)
    claimed = repo.update_guest(
        ev.id,
        guests[0].id,
        {"phone": "+919876543210", "pinHash": "h", "pinSalt": "s", "claimedAt": now},
        expect={"claimedAt": None},
    )
    assert claimed.phone == "+919876543210"
    assert claimed.claimed_at == now

    with pytest.raises(ConditionFailed):
        repo.update_guest(
            ev.id,
            guests[0].id,
            {"phone": "+910000000000"},
            expect={"claimedAt": None},
        )

    # Matching non-null expect succeeds.
    edited = repo.update_guest(
        ev.id,
        guests[0].id,
        {"wheelchair": True, "note": "Need ramp"},
        expect={"phone": "+919876543210"},
    )
    assert edited.wheelchair is True
    assert edited.note == "Need ramp"

    with pytest.raises(NotFoundError):
        repo.update_guest(ev.id, "g_missing00001", {"wheelchair": True})

    repo.delete_guest(ev.id, guests[1].id)
    assert repo.get_guest(ev.id, guests[1].id) is None
    repo.delete_guest(ev.id, guests[1].id)  # idempotent

    # Guest writes never bump event.revision.
    stored = repo.get(ev.id)
    assert stored is not None
    assert stored.event.revision == 2

    with pytest.raises(NotFoundError):
        repo.put_guests("e_missing1", [_make_guest("g_000000000001")])


def test_dynamodb_batch_write_chunks_and_retries_unprocessed() -> None:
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
        ev = _make_event_with_cap()
        ddb_repo.create("user-a", ev)

        original_batch = client.batch_write_item
        chunk_sizes: list[int] = []
        injected_unprocessed = False

        def intercept_batch(**kwargs: object) -> dict[str, object]:
            nonlocal injected_unprocessed
            req_items = kwargs["RequestItems"]  # type: ignore[index]
            batch = req_items[TABLE_NAME]
            chunk_sizes.append(len(batch))
            if not injected_unprocessed and len(batch) > 1:
                injected_unprocessed = True
                resp = original_batch(RequestItems={TABLE_NAME: batch[:-1]})
                resp["UnprocessedItems"] = {TABLE_NAME: [batch[-1]]}
                return resp
            return original_batch(**kwargs)

        client.batch_write_item = intercept_batch  # type: ignore[method-assign]
        guests = [_make_guest(f"g_{i:012x}", name=f"Guest {i}") for i in range(60)]
        ddb_repo.put_guests(ev.id, guests)

        assert injected_unprocessed is True
        assert max(chunk_sizes) <= 25
        assert len(chunk_sizes) >= 4  # 3 chunks + 1 retry
        assert len(ddb_repo.list_guests(ev.id)) == 60


def test_cluster_lifecycle_ownership_transfer_and_delete_empty(repo: EventRepository) -> None:
    ev = _make_event_with_cap(max_cluster_size=3)
    repo.create("user-a", ev)

    g1 = _make_guest("g_000000000001", "Owner")
    g2 = _make_guest("g_000000000002", "Second")
    g3 = _make_guest("g_000000000003", "Third")
    g4 = _make_guest("g_000000000004", "Fourth")
    repo.put_guests(ev.id, [g1, g2, g3, g4])

    c1 = _make_cluster("c_000000000001", owner_id=g1.id, name="Alpha")
    created = repo.create_cluster(ev.id, c1, g1.id, [g2.id])
    assert created.owner_id == g1.id
    assert len(repo.list_clusters(ev.id)) == 1

    # Duplicate cluster ID or already-clustered guest rolls back atomically.
    with pytest.raises(ConditionFailed):
        repo.create_cluster(ev.id, c1, g3.id, [])
    c2 = _make_cluster("c_000000000002", owner_id=g3.id, name="Beta")
    with pytest.raises(ConditionFailed):
        repo.create_cluster(ev.id, c2, g3.id, [g2.id])
    assert repo.get_cluster(ev.id, c2.id) is None
    assert repo.get_guest(ev.id, g3.id).cluster_id is None  # type: ignore[union-attr]

    # Over cap on create is rejected.
    with pytest.raises(ConditionFailed):
        repo.create_cluster(
            ev.id,
            _make_cluster("c_000000000003", owner_id=g3.id),
            g3.id,
            [g4.id, "g_000000000005", "g_000000000006"],
        )

    # Join brings cluster to cap (3).
    joined = repo.join_cluster(ev.id, g3.id, c1.id)
    assert joined.version == 2
    assert repo.join_cluster(ev.id, g3.id, c1.id).version == 2  # idempotent same-cluster join

    # Fourth guest cannot join full cluster.
    with pytest.raises(ConditionFailed):
        repo.join_cluster(ev.id, g4.id, c1.id)

    # Update cluster with optimistic version lock.
    updated = repo.update_cluster(
        ev.id,
        c1.id,
        {"name": "Alpha Renamed", "needs": {"wheelchair": True, "elders": False, "kids": True}},
        expected_version=2,
    )
    assert updated.name == "Alpha Renamed"
    assert updated.needs.wheelchair is True
    assert updated.version == 3
    with pytest.raises(ConditionFailed):
        repo.update_cluster(ev.id, c1.id, {"name": "Stale"}, expected_version=2)

    # Closing blocks new joins even when there is room after g3 leaves.
    repo.leave_cluster(ev.id, g3.id)
    repo.update_cluster(ev.id, c1.id, {"closed": True}, expected_version=4)
    with pytest.raises(ConditionFailed):
        repo.join_cluster(ev.id, g4.id, c1.id)

    # Re-open and test ownership transfer to earliest remaining clusterJoinedAt (g2).
    repo.update_cluster(ev.id, c1.id, {"closed": False}, expected_version=5)
    repo.join_cluster(ev.id, g3.id, c1.id)
    repo.leave_cluster(ev.id, g1.id)
    after_owner_left = repo.get_cluster(ev.id, c1.id)
    assert after_owner_left is not None
    assert after_owner_left.owner_id == g2.id

    # Moving g2 directly into c2 leaves c1 (transfers ownership to g3).
    repo.create_cluster(ev.id, c2, g4.id, [])
    repo.join_cluster(ev.id, g2.id, c2.id)
    assert repo.get_cluster(ev.id, c1.id).owner_id == g3.id  # type: ignore[union-attr]

    # Last member leaving deletes the cluster.
    repo.leave_cluster(ev.id, g3.id)
    assert repo.get_cluster(ev.id, c1.id) is None

    # No cluster operation bumped event.revision.
    stored = repo.get(ev.id)
    assert stored is not None
    assert stored.event.revision == 2

    repo.delete_cluster(ev.id, c2.id)
    assert repo.get_cluster(ev.id, c2.id) is None


def test_invites_disputes_published_plan_and_cascade_delete(repo: EventRepository) -> None:
    ev = _make_event_with_cap()
    repo.create("user-a", ev)

    now = dt.datetime(2026, 12, 20, 10, 0, 0, tzinfo=dt.UTC)
    inv1 = Invite(
        id="i_000000000001",
        clusterId="c_000000000001",
        inviterId="g_000000000001",
        inviteeId="g_000000000002",
        status="pending",
        createdAt=now,
    )
    inv2 = Invite(
        id="i_000000000002",
        clusterId="c_000000000002",
        inviterId="g_000000000003",
        inviteeId="g_000000000004",
        status="accepted",
        createdAt=now,
        respondedAt=now,
    )
    repo.put_invite(ev.id, inv1)
    repo.put_invite(ev.id, inv2)
    assert repo.get_invite(ev.id, inv1.id) == inv1
    assert [i.id for i in repo.list_invites(ev.id, guest_id="g_000000000002")] == [inv1.id]
    assert [i.id for i in repo.list_invites(ev.id, cluster_id="c_000000000002")] == [inv2.id]
    assert [i.id for i in repo.list_invites(ev.id, status="pending")] == [inv1.id]

    updated_inv = repo.update_invite(ev.id, inv1.id, {"status": "rejected", "respondedAt": now})
    assert updated_inv.status == "rejected"
    with pytest.raises(NotFoundError):
        repo.update_invite(ev.id, "i_missing00001", {"status": "cancelled"})

    d1 = Dispute(
        id="d_000000000001",
        guestId="g_000000000001",
        claimantPhone="+919876543210",
        note="My name",
        createdAt=now,
    )
    repo.put_dispute(ev.id, d1)
    assert [d.id for d in repo.list_disputes(ev.id, status="open")] == [d1.id]
    resolved = repo.update_dispute(
        ev.id,
        d1.id,
        {"status": "resolved", "resolution": "incumbent", "resolvedAt": now},
    )
    assert resolved.resolution == "incumbent"
    assert repo.list_disputes(ev.id, status="open") == []
    assert [d.id for d in repo.list_disputes(ev.id, status="resolved")] == [d1.id]

    plan_latest = Plan(
        id="p_latest",
        eventId=ev.id,
        version=1,
        basedOnRevision=2,
        stale=False,
        assignments=[],
        unseated=[],
        stats=PlanStats(status="optimal", objective=0.0, solveMs=5, notes="latest"),
    )
    plan_pub = plan_latest.model_copy(update={"id": "p_published"})
    repo.save_plan(ev.id, plan_latest)
    repo.save_published_plan(ev.id, plan_pub)
    assert repo.get_latest_plan(ev.id).id == "p_latest"  # type: ignore[union-attr]
    assert repo.get_published_plan(ev.id).id == "p_published"  # type: ignore[union-attr]

    # Revision untouched by invites/disputes/plans.
    assert repo.get(ev.id).event.revision == 2  # type: ignore[union-attr]

    # Cascade delete removes all child items.
    repo.put_guests(ev.id, [_make_guest("g_000000000001")])
    assert repo.delete(ev.id) is True
    assert repo.list_guests(ev.id) == []
    assert repo.list_clusters(ev.id) == []
    assert repo.list_invites(ev.id) == []
    assert repo.list_disputes(ev.id) == []
    assert repo.get_latest_plan(ev.id) is None
    assert repo.get_published_plan(ev.id) is None


def test_concurrent_claims_exactly_one_succeeds(repo: EventRepository) -> None:
    ev = _make_event_with_cap()
    repo.create("user-a", ev)
    g = _make_guest("g_000000000001", "Race Guest")
    repo.put_guests(ev.id, [g])

    barrier = threading.Barrier(2)
    now = dt.datetime(2026, 12, 20, 12, 0, 0, tzinfo=dt.UTC)

    def attempt_claim(phone: str) -> str:
        barrier.wait()
        try:
            repo.update_guest(
                ev.id,
                g.id,
                {"phone": phone, "claimedAt": now},
                expect={"claimedAt": None},
            )
            return "won"
        except ConditionFailed:
            return "lost"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_claim, ["+911111111111", "+912222222222"]))

    assert sorted(results) == ["lost", "won"]
    final_guest = repo.get_guest(ev.id, g.id)
    assert final_guest is not None
    assert final_guest.claimed_at == now
    assert final_guest.phone in {"+911111111111", "+912222222222"}


def test_concurrent_joins_with_one_free_slot_admit_only_one(repo: EventRepository) -> None:
    ev = _make_event_with_cap(max_cluster_size=2)
    repo.create("user-a", ev)
    owner = _make_guest("g_000000000001", "Owner")
    racer_a = _make_guest("g_000000000002", "Racer A")
    racer_b = _make_guest("g_000000000003", "Racer B")
    repo.put_guests(ev.id, [owner, racer_a, racer_b])

    cluster = _make_cluster("c_000000000001", owner_id=owner.id, name="TwoMax")
    repo.create_cluster(ev.id, cluster, owner.id, [])

    barrier = threading.Barrier(2)

    def attempt_join(guest_id: str) -> str:
        barrier.wait()
        try:
            repo.join_cluster(ev.id, guest_id, cluster.id)
            return "won"
        except ConditionFailed:
            return "lost"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt_join, [racer_a.id, racer_b.id]))

    assert sorted(results) == ["lost", "won"]
    members = [g for g in repo.list_guests(ev.id) if g.cluster_id == cluster.id]
    assert len(members) == 2


def test_local_dev_mode_uses_memory_repo_with_seeded_collecting_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)
    app = create_app(AppSettings(env="local", auth_mode="dev"))
    repo = app.state.event_repo
    assert isinstance(repo, InMemoryEventRepository)

    stored = repo.get(DEMO_EVENT_ID)
    assert stored is not None
    assert stored.event.settings.phase is Phase.COLLECTING
    guests = repo.list_guests(DEMO_EVENT_ID)
    clusters = repo.list_clusters(DEMO_EVENT_ID)
    assert len(guests) == 20
    assert len(clusters) == 1
    assert clusters[0].id == DEMO_CLUSTER_ID
