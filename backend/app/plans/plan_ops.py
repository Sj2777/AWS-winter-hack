"""Pure plan operations for redesign plan workflows."""

from __future__ import annotations

import copy
from typing import Any

from app.plans import cluster_solver


class PlanOpsError(Exception):
    """Base exception for plan operation failures."""

    code = "internal_error"


class PlanMissing(PlanOpsError):
    code = "not_found"


class PlanStale(PlanOpsError):
    code = "revision_conflict"


class UnknownGuest(PlanOpsError):
    code = "validation_error"


class UnknownTable(PlanOpsError):
    code = "validation_error"


class NoSeatAvailable(PlanOpsError):
    code = "conflict"


def is_stale(plan: dict[str, Any], event_revision: int) -> bool:
    """Return whether a plan was produced from an older event revision."""
    return plan.get("basedOnRevision") != event_revision


def pins_from_published(
    published_plan: dict[str, Any],
    release: tuple[str, ...] | list[str] = (),
) -> list[dict[str, str]]:
    """Return hard pins for all published assignments except released guests."""
    released = set(release)
    return [
        {"guestId": str(a["memberId"]), "tableId": str(a["tableId"])}
        for a in published_plan.get("assignments") or []
        if str(a["memberId"]) not in released
    ]


def build_resolve_problem(
    problem: dict[str, Any],
    published_plan: dict[str, Any],
    release: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Copy a problem and pin all published guests except released guests."""
    resolved = copy.deepcopy(problem)
    resolved["pinnedAssignments"] = pins_from_published(published_plan, release)
    return resolved


def resolve_plan(
    problem: dict[str, Any],
    published_plan: dict[str, Any],
    release: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Resolve a problem while preserving published assignments."""
    return cluster_solver.solve_problem(
        build_resolve_problem(problem, published_plan, release)
    )


def _buffer_share(tables: list[dict[str, Any]], buffer_seats: int) -> dict[str, int]:
    if not tables or buffer_seats <= 0:
        return {str(table["id"]): 0 for table in tables}
    base, remainder = divmod(buffer_seats, len(tables))
    return {
        str(table["id"]): base + (1 if index < remainder else 0)
        for index, table in enumerate(tables)
    }


def _guest_cluster(problem: dict[str, Any], guest_id: str) -> dict[str, Any] | None:
    for cluster in problem.get("clusters") or []:
        if guest_id in {str(member) for member in cluster.get("memberIds") or []}:
            return cluster
    return None


def _wheelchair_warning(
    problem: dict[str, Any],
    guest: dict[str, Any],
    table: dict[str, Any],
    guest_id: str,
) -> str | None:
    cluster = _guest_cluster(problem, guest_id)
    needs_wheelchair = bool((cluster or {}).get("needs", {}).get("wheelchair"))
    if not (needs_wheelchair or guest.get("wheelchair")):
        return None
    if "accessible" not in {str(tag) for tag in table.get("tags") or []}:
        return (
            f"Wheelchair cluster for guest {guest_id} is at "
            f"non-accessible table {table['id']}."
        )
    return None


def _keep_apart_warnings(
    problem: dict[str, Any],
    assignments: dict[str, str],
    guest_id: str,
    table_id: str,
) -> list[str]:
    warnings: list[str] = []
    for constraint in problem.get("constraints") or []:
        if constraint.get("type") != "keep_apart":
            continue
        members = [str(member) for member in constraint.get("memberIds") or []]
        if guest_id not in members or len(members) != 2:
            continue
        other = members[1] if members[0] == guest_id else members[0]
        if assignments.get(other) == table_id:
            warnings.append(
                f"Keep-apart constraint {constraint.get('id', '')} is violated "
                f"by guests {guest_id} and {other}."
            )
    return warnings


def _buffer_warning(
    problem: dict[str, Any],
    guest: dict[str, Any],
    guest_id: str,
    table_id: str,
    assignments: list[dict[str, Any]],
) -> str | None:
    if guest.get("priority", "normal") != "normal":
        return None
    pinned = {
        str(pin["guestId"])
        for pin in problem.get("pinnedAssignments") or []
    }
    if guest_id in pinned:
        return None

    table = next(
        table
        for table in problem.get("tables") or []
        if str(table["id"]) == table_id
    )
    settings = problem.get("settings") or {}
    buffer_share = _buffer_share(
        problem.get("tables") or [],
        int(settings.get("bufferSeats", 0)),
    )
    normal_count = sum(
        1
        for assignment in assignments
        if str(assignment["tableId"]) == table_id
        and str(assignment["memberId"]) in {
            str(candidate["id"])
            for candidate in problem.get("guests") or []
            if candidate.get("priority", "normal") == "normal"
        }
    )
    normal_capacity = int(table.get("seats", 0)) - buffer_share.get(table_id, 0)
    if normal_count > normal_capacity:
        return f"Normal guest {guest_id} is in a buffer seat at table {table_id}."
    return None


def apply_move(
    plan: dict[str, Any],
    problem: dict[str, Any],
    guest_id: str,
    table_id: str,
) -> tuple[dict[str, Any], list[str]]:
    """Apply a manual move to a plan without changing its revision."""
    guest = next(
        (
            guest
            for guest in problem.get("guests") or []
            if str(guest["id"]) == guest_id
        ),
        None,
    )
    if guest is None:
        raise UnknownGuest(f"Unknown guest {guest_id}.")

    table = next(
        (
            table
            for table in problem.get("tables") or []
            if str(table["id"]) == table_id
        ),
        None,
    )
    if table is None:
        raise UnknownTable(f"Unknown table {table_id}.")

    new_plan = copy.deepcopy(plan)
    assignments = new_plan.setdefault("assignments", [])
    current = next(
        (
            assignment
            for assignment in assignments
            if str(assignment["memberId"]) == guest_id
        ),
        None,
    )
    current_table = str(current["tableId"]) if current is not None else None
    target_count = sum(
        1
        for assignment in assignments
        if str(assignment["tableId"]) == table_id
    )
    if current_table != table_id and target_count >= int(table.get("seats", 0)):
        raise NoSeatAvailable(f"Table {table_id} has no free physical seat.")

    if current is None:
        assignments.append(
            {"memberId": guest_id, "tableId": table_id, "tentative": False}
        )
    else:
        current["tableId"] = table_id

    unseated = new_plan.setdefault("unseated", [])
    new_plan["unseated"] = [
        str(member) for member in unseated if str(member) != guest_id
    ]
    reasons = new_plan.setdefault("unseatedReasons", {})
    reasons.pop(guest_id, None)

    assignment_map = {
        str(assignment["memberId"]): str(assignment["tableId"])
        for assignment in assignments
    }
    warnings: list[str] = []
    wheelchair_warning = _wheelchair_warning(problem, guest, table, guest_id)
    if wheelchair_warning:
        warnings.append(wheelchair_warning)
    warnings.extend(
        _keep_apart_warnings(problem, assignment_map, guest_id, table_id)
    )
    buffer_warning = _buffer_warning(
        problem,
        guest,
        guest_id,
        table_id,
        assignments,
    )
    if buffer_warning:
        warnings.append(buffer_warning)
    return new_plan, warnings


def check_publishable(
    latest_plan: dict[str, Any] | None,
    event_revision: int,
) -> None:
    """Raise when a latest plan is missing or stale."""
    if latest_plan is None:
        raise PlanMissing("No latest plan is available.")
    if is_stale(latest_plan, event_revision):
        raise PlanStale("The latest plan is stale.")
