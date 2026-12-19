"""Pure readiness calculation service for Step 3."""

from __future__ import annotations

from typing import Any, get_args

from app.domain.models import (
    Event,
    Plan,
    Readiness,
    ReadinessCapacity,
    ReadinessCounts,
    ReadinessCode,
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


def compute_readiness_clusters(
    problem: dict[str, Any],
    *,
    pending_count: int = 0,
    open_disputes: int = 0,
    unclaimed_count: int = 0,
    expected_guests: int | None = None,
    deadline_passed_not_frozen: bool = False,
    latest_plan: Plan | None = None,
    contract_only: bool = True,
) -> Readiness:
    """Compute advisory cluster-aware readiness without changing legacy readiness."""
    if not isinstance(problem, dict):
        problem = {}
    try:
        tables = [t for t in list(problem.get("tables") or []) if isinstance(t, dict)]
        guests = [g for g in list(problem.get("guests") or []) if isinstance(g, dict)]
        clusters = [c for c in list(problem.get("clusters") or []) if isinstance(c, dict)]
        settings = problem.get("settings") or {}
        buffer_seats = max(0, int(settings.get("bufferSeats") or 0))
        senior_age = max(0, int(settings.get("seniorAge") or 60))
    except (AttributeError, TypeError, ValueError):
        tables = []
        guests = []
        clusters = []
        buffer_seats = 0
        senior_age = 60

    def _safe_int(value: Any) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    tables_count = len(tables)
    seats_count = sum(max(0, _safe_int(t.get("seats"))) for t in tables)
    normal_count = sum(
        1
        for guest in guests
        if str(guest.get("priority") or "normal") == "normal"
    )
    seniors_count = sum(
        1
        for guest in guests
        if _safe_int(guest.get("age")) >= senior_age
    )
    wheelchair_count = sum(
        1
        for guest in guests
        if bool(guest.get("wheelchair"))
        or any(
            bool(cluster.get("needs", {}).get("wheelchair"))
            and str(guest.get("id")) in cluster.get("memberIds", [])
            for cluster in clusters
        )
    )
    warm_tables = sum("warm" in (t.get("tags") or []) for t in tables)
    warm_seats = sum(
        max(0, _safe_int(t.get("seats")))
        for t in tables
        if "warm" in (t.get("tags") or [])
    )
    accessible_tables = sum("accessible" in (t.get("tags") or []) for t in tables)
    accessible_seats = sum(
        max(0, _safe_int(t.get("seats")))
        for t in tables
        if "accessible" in (t.get("tags") or [])
    )

    issues: list[ReadinessIssue] = []

    contract_codes = set(get_args(ReadinessCode))

    def issue(severity: str, code: str, message: str) -> None:
        if contract_only and code not in contract_codes:
            return
        if contract_only:
            issues.append(ReadinessIssue(severity=severity, code=code, message=message))
        else:
            issues.append(
                ReadinessIssue.model_construct(
                    severity=severity,
                    code=code,
                    message=message,
                )
            )

    if tables_count == 0:
        issue("error", "no_tables", "Add at least one table before generating a plan.")
    if len(guests) == 0:
        issue("error", "no_guests", "Add at least one guest before generating a plan.")
    if normal_count > max(0, seats_count - buffer_seats):
        issue(
            "error",
            "over_capacity",
            f"Normal guests ({normal_count}) exceed normal seats ({max(0, seats_count - buffer_seats)}).",
        )

    if expected_guests is not None and expected_guests != len(guests):
        issue(
            "warning",
            "expected_guests_mismatch",
            f"Expected guests ({expected_guests}) differs from entered guests ({len(guests)}).",
        )

    wheelchair_need = wheelchair_count > 0
    if wheelchair_need and accessible_tables == 0:
        issue(
            "warning",
            "no_accessible_tables",
            f"{wheelchair_count} guest(s) require wheelchair access, but no table is marked accessible.",
        )

    from app.plans.cluster_solver import oversized_cluster_ids

    try:
        oversized = oversized_cluster_ids(problem)
    except (AttributeError, KeyError, TypeError, ValueError):
        oversized = []
    if oversized:
        issue(
            "warning",
            "cluster_larger_than_table",
            f"Clusters larger than the largest table's normal capacity: {', '.join(oversized)}.",
        )

    if pending_count > 0:
        issue(
            "warning",
            "pending_queue",
            f"{pending_count} pending guest(s) remain in the queue.",
        )
    if open_disputes > 0:
        issue(
            "warning",
            "open_disputes",
            f"{open_disputes} open dispute(s) remain.",
        )
    if deadline_passed_not_frozen:
        issue(
            "warning",
            "deadline_passed_not_frozen",
            "The deadline has passed but the event is not frozen.",
        )

    if latest_plan is not None:
        accessible_ids = {
            str(t.get("id"))
            for t in tables
            if "accessible" in (t.get("tags") or [])
        }
        try:
            assigned_tables = {
                str(a.member_id): str(a.table_id)
                for a in latest_plan.assignments
            }
        except (AttributeError, TypeError):
            assigned_tables = {}
        review_ids = [
            str(g.get("id"))
            for g in guests
            if bool(g.get("wheelchair"))
            and str(g.get("id")) in assigned_tables
            and assigned_tables[str(g.get("id"))] not in accessible_ids
        ]
        if review_ids:
            issue(
                "warning",
                "no_accessible_tables",
                "Wheelchair users assigned to non-accessible tables: "
                + ", ".join(review_ids)
                + ".",
            )

    if unclaimed_count > 0:
        issue(
            "info",
            "unclaimed_guests",
            f"{unclaimed_count} guest(s) remain unclaimed.",
        )
    if seniors_count > 0 and warm_tables == 0:
        issue(
            "info",
            "no_warm_tables",
            f"{seniors_count} senior guest(s) prefer warm tables, but no table is marked warm.",
        )
    if seniors_count > warm_seats and warm_tables > 0:
        issue(
            "info",
            "few_warm_seats",
            f"Senior guests ({seniors_count}) exceed warm seats ({warm_seats}).",
        )
    if seats_count > 0 and normal_count <= seats_count:
        free_seats = seats_count - normal_count
        if free_seats * 100 < 5 * seats_count:
            issue(
                "info",
                "low_buffer",
                f"Only {free_seats} spare seat(s) out of {seats_count} (below 5% buffer).",
            )

    ready = not any(i.severity == "error" for i in issues)
    return Readiness(
        revision=int(problem.get("revision") or 0),
        counts=ReadinessCounts(
            families=0,
            members=len(guests),
            confirmed=len(guests),
            uncertain=0,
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
