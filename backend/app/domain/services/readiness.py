"""Pure readiness calculation service for Step 3."""

from __future__ import annotations

from app.domain.models import (
    Event,
    Plan,
    Readiness,
    ReadinessCapacity,
    ReadinessCounts,
    ReadinessIssue,
)
from app.domain.services.events import get_event_for_user
from app.repo.base import EventRepository


def compute_readiness(
    event: Event,
    *,
    senior_age: int = 60,
    low_buffer_pct: int = 5,
    plan: Plan | None = None,
) -> Readiness:
    """Compute guest counts, table capacity, issues, and ready status for an event."""
    families_count = len(event.families)
    members_count = 0
    uncertain_count = 0
    seniors_count = 0
    wheelchair_count = 0

    for family in event.families:
        for member in family.members:
            members_count += 1
            if member.uncertain:
                uncertain_count += 1
            if member.age >= senior_age:
                seniors_count += 1
            if member.wheelchair:
                wheelchair_count += 1

    confirmed_count = members_count - uncertain_count

    tables_count = len(event.tables)
    seats_count = 0
    warm_tables = 0
    warm_seats = 0
    accessible_tables = 0
    accessible_seats = 0

    for table in event.tables:
        seats_count += table.seats
        if "warm" in table.tags:
            warm_tables += 1
            warm_seats += table.seats
        if "accessible" in table.tags:
            accessible_tables += 1
            accessible_seats += table.seats

    issues: list[ReadinessIssue] = []

    if tables_count == 0:
        issues.append(
            ReadinessIssue(
                severity="error",
                code="no_tables",
                message="Add at least one table before generating a plan.",
            )
        )
    if members_count == 0:
        issues.append(
            ReadinessIssue(
                severity="error",
                code="no_guests",
                message="Add at least one guest before generating a plan.",
            )
        )
    if members_count > seats_count:
        issues.append(
            ReadinessIssue(
                severity="error",
                code="over_capacity",
                message=(
                    f"Total guests ({members_count}, including uncertain) "
                    f"exceed total seats ({seats_count})."
                ),
            )
        )

    expected = event.settings.expected_guests
    if expected is not None and expected != members_count:
        issues.append(
            ReadinessIssue(
                severity="warning",
                code="expected_guests_mismatch",
                message=(
                    f"Expected guests ({expected}) differs from entered guests ({members_count})."
                ),
            )
        )
    if wheelchair_count > 0 and accessible_tables == 0:
        issues.append(
            ReadinessIssue(
                severity="warning",
                code="no_accessible_tables",
                message=(
                    f"{wheelchair_count} guest(s) require wheelchair access, "
                    "but no table is marked accessible. They can still be seated. "
                    "Confirm access arrangements in the venue."
                ),
            )
        )
    if seniors_count > 0 and warm_tables == 0:
        issues.append(
            ReadinessIssue(
                severity="info",
                code="no_warm_tables",
                message=(
                    f"{seniors_count} senior guest(s) prefer warm tables, "
                    "but no table is marked warm."
                ),
            )
        )

    if seniors_count > warm_seats and warm_tables > 0:
        issues.append(
            ReadinessIssue(
                severity="info",
                code="few_warm_seats",
                message=(
                    f"Senior guests ({seniors_count}) exceed warm seats ({warm_seats}). Some may use other tables."
                ),
            )
        )

    if wheelchair_count > accessible_seats and accessible_tables > 0:
        issues.append(
            ReadinessIssue(
                severity="warning",
                code="no_accessible_tables",
                message=f"{wheelchair_count} guests require access, but accessible tables have only {accessible_seats} seats. Other tables may be used.",
            )
        )

    if plan is not None and plan.based_on_revision == event.revision:
        accessible_ids = {table.id for table in event.tables if "accessible" in table.tags}
        assigned_tables = {a.member_id: a.table_id for a in plan.assignments}
        review_names = [
            member.name
            for family in event.families
            for member in family.members
            if member.wheelchair and member.id in assigned_tables
            and assigned_tables[member.id] not in accessible_ids
        ]
        if review_names:
            issues.append(ReadinessIssue(
                severity="warning",
                code="no_accessible_tables",
                message=(
                    "Wheelchair users assigned to tables without the accessible tag: "
                    + ", ".join(review_names)
                    + ". Confirm accessible routes and seating before the event."
                ),
            ))

    if seats_count > 0 and members_count <= seats_count:
        free_seats = seats_count - members_count
        if free_seats * 100 < low_buffer_pct * seats_count:
            issues.append(
                ReadinessIssue(
                    severity="info",
                    code="low_buffer",
                    message=(
                        f"Only {free_seats} spare seat(s) out of {seats_count} "
                        f"(below {low_buffer_pct}% buffer)."
                    ),
                )
            )

    ready = not any(issue.severity == "error" for issue in issues)

    return Readiness(
        revision=event.revision,
        counts=ReadinessCounts(
            families=families_count,
            members=members_count,
            confirmed=confirmed_count,
            uncertain=uncertain_count,
            seniors=seniors_count,
            wheelchair=wheelchair_count,
        ),
        capacity=ReadinessCapacity(
            tables=tables_count,
            seats=seats_count,
            warmTables=warm_tables,
            warmSeats=warm_seats,
            accessibleTables=accessible_tables,
            accessibleSeats=accessible_seats,
        ),
        issues=issues,
        ready=ready,
    )


def get_event_readiness(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    *,
    senior_age: int = 60,
    low_buffer_pct: int = 5,
) -> Readiness:
    """Fetch an owned event and compute its readiness summary."""
    event = get_event_for_user(repo, user_id, event_id)
    return compute_readiness(
        event, senior_age=senior_age, low_buffer_pct=low_buffer_pct,
        plan=repo.get_latest_plan(event_id),
    )
