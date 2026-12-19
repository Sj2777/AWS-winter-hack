"""Seed Sample Event 4 (250-guest Excel dataset) for local dev mode."""

from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path

from app.config import Settings
from app.domain.models import (
    Constraint,
    Event,
    Family,
    Member,
    Plan,
    Table,
)
from app.domain.models import Settings as EventSettings
from app.domain.services.csv_import import parse_guests_csv
from app.domain.services.problem_builder import build_problem
from app.plans.generator import PlanGenerator
from app.repo.base import EventRepository

_DEFAULT_USER = "planner@shaadiseating.test"
_DATA_CSV_PATH = Path(__file__).resolve().parents[4] / "data" / "sample_event_4_guests.csv"
_CACHED_SAMPLE4: tuple[Event, Plan] | None = None


def seed_sample_event_4(
    repo: EventRepository,
    generator: PlanGenerator,
    settings: Settings,
) -> None:
    """Create Sample Event 4 with 250 guests and 28 tables, and generate its CP-SAT plan."""
    global _CACHED_SAMPLE4
    if not _DATA_CSV_PATH.exists():
        return
    if repo.get("e_sample4") is not None:
        return

    if _CACHED_SAMPLE4 is not None:
        cached_ev, cached_plan = _CACHED_SAMPLE4
        repo.create(_DEFAULT_USER, copy.deepcopy(cached_ev))
        repo.save_plan(cached_ev.id, copy.deepcopy(cached_plan))
        return

    csv_text = _DATA_CSV_PATH.read_text(encoding="utf-8")
    parsed = parse_guests_csv(csv_text)
    if parsed.errors:
        raise ValueError("Sample Event 4 CSV contains invalid rows.")
    families = [
        Family(
            id=f"f_s4{row.row:06x}",
            name=row.name,
            members=[
                Member(
                    id=f"m_s4{row.row:06x}",
                    name=row.name,
                    age=row.age,
                    uncertain=False,
                    wheelchair=row.wheelchair,
                    familySide=row.family_side,
                )
            ],
        )
        for row in parsed.rows
    ]

    # The sample CSV has no household IDs. Give its fictional toddler and
    # accompanying adult an explicit shared family for the child seating rule.
    toddler_family = next(
        (f for f in families if any(m.name == "Aarav (Toddler)" for m in f.members)), None
    )
    adult_family = next(
        (f for f in families if any(m.name == "Priya (Cousin Mom)" for m in f.members)), None
    )
    if toddler_family and adult_family and toddler_family is not adult_family:
        toddler = next(m for m in toddler_family.members if m.name == "Aarav (Toddler)")
        toddler_family.members.remove(toddler)
        adult_family.members.append(toddler)
        families = [f for f in families if f.members]

    tables: list[Table] = []
    for idx in range(1, 29):
        tags: list[str] = []
        if 1 <= idx <= 2:
            tags = ["warm", "accessible"]
        elif 3 <= idx <= 8:
            tags = ["warm"]
        elif 9 <= idx <= 12:
            tags = ["accessible"]
        tables.append(
            Table(
                id=f"t_s4{idx:04d}",
                label=f"T{idx:02d}",
                seats=10,
                tags=tags,  # type: ignore[arg-type]
                position=None,
            )
        )

    uncle_a_id: str | None = None
    uncle_b_id: str | None = None
    for fam in families:
        for m in fam.members:
            lower_name = m.name.lower()
            if "chacha harish" in lower_name:
                uncle_a_id = m.id
            elif "mama suresh" in lower_name:
                uncle_b_id = m.id

    constraints: list[Constraint] = []
    if uncle_a_id and uncle_b_id and uncle_a_id != uncle_b_id:
        constraints.append(
            Constraint(
                id="c_s4dispute",
                type="keep_apart",
                memberIds=[uncle_a_id, uncle_b_id],
            )
        )

    now = dt.datetime.now(dt.UTC)
    ev = Event(
        id="e_sample4",
        name="Sample Event 4",
        date=dt.date(2026, 12, 20),
        revision=1,
        createdAt=now,
        updatedAt=now,
        settings=EventSettings(expectedGuests=250, defaultSeatsPerTable=10),
        tables=tables,
        blueprint=None,
        families=families,
        constraints=constraints,
    )
    repo.create(_DEFAULT_USER, ev)

    problem = build_problem(ev, settings=settings)
    problem["eventId"] = ev.id
    problem["revision"] = ev.revision
    problem["version"] = 1
    plan = generator.generate(problem)
    repo.save_plan(ev.id, plan)
    _CACHED_SAMPLE4 = (copy.deepcopy(ev), copy.deepcopy(plan))
