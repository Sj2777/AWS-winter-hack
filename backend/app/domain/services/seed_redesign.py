"""Seed one redesign demo event in collecting phase for local dev mode."""

from __future__ import annotations

import datetime as dt

from app.domain.models import (
    Cluster,
    ClusterNeeds,
    Event,
    Guest,
    Phase,
    Position,
    Table,
)
from app.domain.models import Settings as EventSettings
from app.repo.base import EventRepository

_DEFAULT_USER = "planner@shaadiseating.test"
DEMO_EVENT_ID = "e_demo2027"
DEMO_CLUSTER_ID = "c_demo0001"

_DEMO_GUEST_SPECS: list[tuple[str, str, int, bool, str | None, int]] = [
    ("g_demo000001", "Ramesh Sharma", 72, False, "bride", 2),
    ("g_demo000002", "Anita Sharma", 68, False, "bride", 2),
    ("g_demo000003", "Kabir Sharma", 42, True, "bride", 1),
    ("g_demo000004", "Tara Sharma", 16, False, "bride", 0),
    ("g_demo000005", "Suresh Verma", 64, False, "groom", 1),
    ("g_demo000006", "Meera Verma", 38, False, "groom", 0),
    ("g_demo000007", "Aryan Verma", 10, False, "groom", 0),
    ("g_demo000008", "Harish Khanna", 75, False, "bride", 1),
    ("g_demo000009", "Leela Khanna", 70, True, "bride", 1),
    ("g_demo000010", "Simran Khanna", 45, False, "bride", 0),
    ("g_demo000011", "Veer Khanna", 20, False, "bride", 0),
    ("g_demo000012", "Lakshmi Iyer", 58, False, "groom", 0),
    ("g_demo000013", "Karthik Iyer", 35, False, "groom", 0),
    ("g_demo000014", "Nila Iyer", 12, False, "groom", 0),
    ("g_demo000015", "Rajesh Rao", 62, False, "bride", 1),
    ("g_demo000016", "Priya Rao", 40, False, "bride", 0),
    ("g_demo000017", "Arjun Rao", 8, False, "bride", 0),
    ("g_demo000018", "Amit Das", 55, False, "groom", 0),
    ("g_demo000019", "Maya Das", 52, False, "groom", 0),
    ("g_demo000020", "Soham Das", 28, False, "groom", 0),
]


def seed_redesign_demo_event(repo: EventRepository) -> None:
    """Seed one collecting event with 20 guests and 1 cluster if absent."""
    if repo.get(DEMO_EVENT_ID) is not None:
        return

    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    deadline = now + dt.timedelta(days=14)
    tables = [
        Table(
            id="t_demo0001",
            label="T1",
            seats=10,
            tags=["warm", "accessible"],
            position=Position(x=0.25, y=0.3),
        ),
        Table(
            id="t_demo0002",
            label="T2",
            seats=10,
            tags=["warm"],
            position=Position(x=0.5, y=0.3),
        ),
        Table(
            id="t_demo0003",
            label="T3",
            seats=10,
            tags=["accessible"],
            position=Position(x=0.75, y=0.3),
        ),
        Table(
            id="t_demo0004",
            label="T4",
            seats=10,
            tags=[],
            position=Position(x=0.5, y=0.65),
        ),
    ]
    event = Event(
        id=DEMO_EVENT_ID,
        name="Sharma–Verma Reception (Demo)",
        date=(now + dt.timedelta(days=30)).date(),
        revision=1,
        createdAt=now,
        updatedAt=now,
        settings=EventSettings(
            expectedGuests=20,
            defaultSeatsPerTable=10,
            bufferSeats=4,
            sponsorLimit=2,
            maxClusterSize=12,
            deadline=deadline,
            phase=Phase.COLLECTING,
        ),
        tables=tables,
        blueprint=None,
        families=[],
        constraints=[],
    )
    repo.create(_DEFAULT_USER, event)

    guests = [
        Guest(
            id=gid,
            name=name,
            age=age,
            source="csv",
            status="invited",
            familySide=side,  # type: ignore[arg-type]
            vipTier=vip,
            wheelchair=wheelchair,
            createdAt=now,
            updatedAt=now,
        )
        for gid, name, age, wheelchair, side, vip in _DEMO_GUEST_SPECS
    ]
    repo.put_guests(DEMO_EVENT_ID, guests)

    cluster = Cluster(
        id=DEMO_CLUSTER_ID,
        name="Sharma Family",
        ownerId="g_demo000001",
        needs=ClusterNeeds(wheelchair=True, elders=True, kids=True),
        closed=False,
        pinnedTableId=None,
        version=1,
        createdAt=now,
    )
    repo.create_cluster(
        DEMO_EVENT_ID,
        cluster,
        owner_id="g_demo000001",
        add_guest_ids=["g_demo000002", "g_demo000003", "g_demo000004"],
    )
