"""Solver problem builder service.

Contains both:
- Legacy ``families[]`` builder (``build_problem``, ``get_event_problem``) —
  kept untouched until RS-6 removes it.
- Redesign cluster ``ProblemInput`` builder (``build_problem_input``,
  ``validate_problem_input``) — pure, deterministic, no repo calls (RS-5).
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.domain.models import (
    Event,
    ProblemParams,
    ProblemSettings,
    ProblemTable,
)
from app.domain.models import LegacyProblemInput as ProblemInput
from app.domain.services.events import get_event_for_user
from app.repo.base import EventRepository

_DEFAULT_SENIOR_AGE = 60
_MAX_GUESTS = 1000
_NORMAL_STATUSES = frozenset({"invited", "approved"})
_LOW_STATUSES = frozenset({"pending"})
_EXCLUDED_STATUSES = frozenset({"rejected"})


# legacy path to be removed in RS-6
def build_problem(event: Event, settings: Settings | None = None) -> dict[str, Any]:
    """Convert a stored Event into the legacy solver ProblemInput JSON dictionary."""
    senior_age = settings.senior_age if settings is not None else _DEFAULT_SENIOR_AGE
    time_limit_sec = settings.solver_time_limit_sec if settings is not None else 15
    seed = settings.solver_seed if settings is not None else 42

    problem = ProblemInput(
        families=event.families,
        constraints=event.constraints,
        tables=[
            ProblemTable(
                id=table.id,
                seats=table.seats,
                tags=table.tags,
                position=table.position,
            )
            for table in event.tables
        ],
        settings=ProblemSettings(seniorAge=senior_age),
        params=ProblemParams(timeLimitSec=time_limit_sec, seed=seed),
    )
    return problem.model_dump(mode="json", by_alias=True, exclude_unset=True)


# legacy path to be removed in RS-6
def get_event_problem(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    settings: Settings,
) -> dict[str, Any]:
    """Verify event ownership and build the legacy solver problem input."""
    event = get_event_for_user(repo, user_id, event_id)
    return build_problem(event, settings=settings)


# --- Redesign cluster ProblemInput builder (RS-5) ----------------------------


class ProblemBuildError(ValueError):
    """Raised when event/guest/cluster data cannot produce a valid ProblemInput."""


@dataclass(frozen=True)
class BuildResult:
    """Output of ``build_problem_input``."""

    problem: dict[str, Any]
    warnings: list[dict[str, Any]]


def _get(obj: Any, name: str, default: Any = None) -> Any:
    """Read an attribute or dict key safely (supports dicts and Pydantic models)."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _warn(warnings: list[dict[str, Any]], code: str, message: str, ids: list[str] | None = None) -> None:
    warnings.append({"code": code, "message": message, "ids": list(ids or [])})


def _grid_positions(count: int) -> list[dict[str, float]]:
    """Generate deterministic normalised 0..1 row-major grid positions."""
    if count <= 0:
        return []
    if count == 1:
        return [{"x": 0.5, "y": 0.5}]
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    positions: list[dict[str, float]] = []
    for idx in range(count):
        r, c = divmod(idx, cols)
        x = 0.5 if cols == 1 else round(0.1 + c * (0.8 / (cols - 1)), 4)
        y = 0.5 if rows == 1 else round(0.1 + r * (0.8 / (rows - 1)), 4)
        positions.append({"x": x, "y": y})
    return positions


def validate_problem_input(problem: dict[str, Any]) -> None:
    """Validate structural invariants on a redesign ProblemInput dict.

    Raises ``ProblemBuildError`` with a clear message on any invariant violation.
    """
    guests = problem.get("guests") or []
    clusters = problem.get("clusters") or []
    tables = problem.get("tables") or []
    constraints = problem.get("constraints") or []
    pins = problem.get("pinnedAssignments") or []

    guest_ids = [str(g["id"]) for g in guests]
    if len(guest_ids) != len(set(guest_ids)):
        dups = sorted(gid for gid, cnt in Counter(guest_ids).items() if cnt > 1)
        raise ProblemBuildError(f"Duplicate guest ids in ProblemInput: {dups}")
    guest_set = set(guest_ids)

    table_ids = [str(t["id"]) for t in tables]
    if len(table_ids) != len(set(table_ids)):
        dups = sorted(tid for tid, cnt in Counter(table_ids).items() if cnt > 1)
        raise ProblemBuildError(f"Duplicate table ids in ProblemInput: {dups}")

    cluster_ids = [str(c["id"]) for c in clusters]
    if len(cluster_ids) != len(set(cluster_ids)):
        dups = sorted(cid for cid, cnt in Counter(cluster_ids).items() if cnt > 1)
        raise ProblemBuildError(f"Duplicate cluster ids in ProblemInput: {dups}")

    membership: Counter[str] = Counter()
    for c in clusters:
        cid = str(c["id"])
        for mid in c.get("memberIds") or []:
            mid_s = str(mid)
            if mid_s not in guest_set:
                raise ProblemBuildError(f"Cluster {cid} references unknown guest {mid_s}.")
            membership[mid_s] += 1

    for gid in sorted(guest_set):
        cnt = membership[gid]
        if cnt != 1:
            raise ProblemBuildError(f"Guest {gid} appears in {cnt} clusters (expected 1).")

    for con in constraints:
        cid = str(con.get("id", ""))
        mids = [str(m) for m in (con.get("memberIds") or [])]
        if len(mids) != 2 or mids[0] == mids[1]:
            raise ProblemBuildError(f"Constraint {cid} must have 2 distinct memberIds.")
        for mid in mids:
            if mid not in guest_set:
                raise ProblemBuildError(f"Constraint {cid} references unknown guest {mid}.")

    for pin in pins:
        gid = str(pin.get("guestId", ""))
        if gid not in guest_set:
            raise ProblemBuildError(f"Pin references unknown guest {gid}.")


def build_problem_input(
    event: Any,
    guests: list[Any],
    clusters: list[Any],
    *,
    pinned_assignments: list[dict[str, str]] | None = None,
    seed: int = 1,
    time_limit_sec: int = 15,
    senior_age: int | None = None,
) -> BuildResult:
    """Build a deterministic redesign ``ProblemInput`` dict from plain data.

    No repo calls. Accepts dicts or model objects (reads fields via ``_get``).
    """
    warnings: list[dict[str, Any]] = []

    event_id = str(_get(event, "id", ""))
    revision = int(_get(event, "revision", 0))
    ev_settings = _get(event, "settings", None)

    # settings.bufferSeats may not exist on legacy EventSettings yet -> safe default 0.
    raw_buffer = _get(ev_settings, "bufferSeats", None)
    if raw_buffer is None:
        raw_buffer = _get(ev_settings, "buffer_seats", 0)
    buffer_seats = max(0, int(raw_buffer or 0))

    if senior_age is not None:
        resolved_senior_age = int(senior_age)
    else:
        ev_senior = _get(ev_settings, "seniorAge", None)
        if ev_senior is None:
            ev_senior = _get(ev_settings, "senior_age", None)
        resolved_senior_age = int(ev_senior) if ev_senior is not None else _DEFAULT_SENIOR_AGE

    # --- 1. Guests (exclude rejected; strip all private fields) -------------
    out_guests: list[dict[str, Any]] = []
    guest_cluster_ref: dict[str, str | None] = {}
    guest_wheelchair: dict[str, bool] = {}
    guest_raw: dict[str, Any] = {}

    for g in guests:
        status = str(_get(g, "status", "")).strip().lower()
        if status in _EXCLUDED_STATUSES:
            continue
        if status in _NORMAL_STATUSES:
            priority = "normal"
        elif status in _LOW_STATUSES:
            priority = "low"
        else:
            gid_err = str(_get(g, "id", "<unknown>"))
            raise ProblemBuildError(f"Guest {gid_err} has unknown status: {status!r}")

        gid = str(_get(g, "id"))
        wc = bool(_get(g, "wheelchair", False))
        family_side = _get(g, "familySide", None)
        if family_side is None and hasattr(g, "family_side"):
            family_side = getattr(g, "family_side")
        vip_tier = _get(g, "vipTier", None)
        if vip_tier is None and hasattr(g, "vip_tier"):
            vip_tier = getattr(g, "vip_tier")
        cid_ref = _get(g, "clusterId", None)
        if cid_ref is None and hasattr(g, "cluster_id"):
            cid_ref = getattr(g, "cluster_id")

        out_guests.append(
            {
                "id": gid,
                "name": str(_get(g, "name", "")),
                "age": int(_get(g, "age", 0)),
                "priority": priority,
                "familySide": family_side,
                "vipTier": int(vip_tier or 0),
                "wheelchair": wc,
            }
        )
        guest_cluster_ref[gid] = str(cid_ref) if cid_ref is not None else None
        guest_wheelchair[gid] = wc
        guest_raw[gid] = g

    if len(out_guests) > _MAX_GUESTS:
        raise ProblemBuildError(
            f"Too many seatable guests ({len(out_guests)} > max {_MAX_GUESTS})."
        )

    out_guests.sort(key=lambda g: g["id"])
    seatable_ids = {g["id"] for g in out_guests}
    cluster_by_id: dict[str, Any] = {str(_get(c, "id")): c for c in clusters}

    # Claims with no seating requests default to a hard same-table family group.
    # Existing organiser/guest clusters take precedence over this automatic grouping.
    family_buckets: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in out_guests:
        gid = row["id"]
        raw = guest_raw[gid]
        if guest_cluster_ref[gid] is not None:
            continue
        if str(_get(raw, "note", "") or "").strip() or _get(raw, "wantsToSitWith", None) or _get(raw, "wants_to_sit_with", None):
            continue
        surname = row["name"].strip().split()[-1].casefold() if row["name"].strip() else ""
        side = str(row["familySide"] or "").casefold()
        if surname and side:
            family_buckets[(surname, side)].append(gid)
    for (surname, side), member_ids in sorted(family_buckets.items()):
        if len(member_ids) > 1:
            family_cid = f"auto_family_{side}_{surname}"
            for gid in member_ids:
                guest_cluster_ref[gid] = family_cid
            cluster_by_id[family_cid] = {
                "id": family_cid,
                "needs": {},
                "closed": False,
            }

    # A child under ten who selected an accompanying guest inherits that guest's
    # cluster, making the parent-child same-table requirement hard in the solver.
    for child_id in sorted(seatable_ids):
        child = guest_raw[child_id]
        if int(_get(child, "age", 0)) >= 10:
            continue
        parent_id = None
        for candidate_id in sorted(seatable_ids):
            if candidate_id == child_id:
                continue
            candidate = guest_raw[candidate_id]
            selected = _get(candidate, "wantsToSitWith", None) or _get(candidate, "wants_to_sit_with", None) or []
            if child_id in {str(pid) for pid in selected}:
                parent_id = candidate_id
                break
        if parent_id is None:
            continue
        parent_cluster = guest_cluster_ref[parent_id]
        child_cluster = guest_cluster_ref[child_id]
        if parent_cluster and child_cluster and parent_cluster != child_cluster:
            # Merge the child into the parent's hard cluster. This preserves the
            # parent as the anchor for the child constraint.
            for member_id, current_cluster in list(guest_cluster_ref.items()):
                if current_cluster == child_cluster:
                    guest_cluster_ref[member_id] = parent_cluster
        elif parent_cluster:
            guest_cluster_ref[child_id] = parent_cluster
        elif child_cluster:
            guest_cluster_ref[parent_id] = child_cluster
        else:
            child_cid = f"auto_child_{child_id}_{parent_id}"
            guest_cluster_ref[child_id] = child_cid
            guest_cluster_ref[parent_id] = child_cid
            cluster_by_id[child_cid] = {"id": child_cid, "needs": {}, "closed": False}

    # --- 2. Clusters (membership derived from guest.clusterId) --------------
    members_by_cluster: dict[str, list[str]] = defaultdict(list)
    singleton_guest_ids: list[str] = []

    for gid in sorted(seatable_ids):
        cid_ref = guest_cluster_ref[gid]
        if cid_ref is None:
            singleton_guest_ids.append(gid)
        elif cid_ref not in cluster_by_id:
            _warn(
                warnings,
                "dangling_cluster",
                f"Guest {gid} references missing cluster {cid_ref}; treating as unclustered.",
                [gid, cid_ref],
            )
            singleton_guest_ids.append(gid)
        else:
            members_by_cluster[cid_ref].append(gid)

    out_clusters: list[dict[str, Any]] = []
    for cid in sorted(cluster_by_id):
        mids = sorted(members_by_cluster.get(cid, []))
        if not mids:
            _warn(
                warnings,
                "empty_cluster_dropped",
                f"Cluster {cid} has no seatable members and was dropped.",
                [cid],
            )
            continue
        c_obj = cluster_by_id[cid]
        needs_obj = _get(c_obj, "needs", None) or {}
        eff_wc = bool(_get(needs_obj, "wheelchair", False)) or any(
            guest_wheelchair[m] for m in mids
        )
        eff_elders = bool(_get(needs_obj, "elders", False))
        eff_kids = bool(_get(needs_obj, "kids", False))
        pinned_tid = _get(c_obj, "pinnedTableId", None)
        if pinned_tid is None and hasattr(c_obj, "pinned_table_id"):
            pinned_tid = getattr(c_obj, "pinned_table_id")

        out_clusters.append(
            {
                "id": cid,
                "memberIds": mids,
                "needs": {
                    "wheelchair": eff_wc,
                    "elders": eff_elders,
                    "kids": eff_kids,
                },
                "pinnedTableId": str(pinned_tid) if pinned_tid is not None else None,
                "closed": bool(_get(c_obj, "closed", False)),
            }
        )

    for gid in singleton_guest_ids:
        out_clusters.append(
            {
                "id": f"s_{gid}",
                "memberIds": [gid],
                "needs": {
                    "wheelchair": guest_wheelchair[gid],
                    "elders": False,
                    "kids": False,
                },
                "pinnedTableId": None,
                "closed": False,
            }
        )

    out_clusters.sort(key=lambda c: c["id"])

    # --- 3. Tables (preserve PROBLEM order — buffer_share depends on order) -
    raw_tables = list(_get(event, "tables", None) or [])
    missing_pos = any(_get(t, "position", None) is None for t in raw_tables)
    grid_pos = _grid_positions(len(raw_tables)) if missing_pos else []
    if missing_pos and raw_tables:
        _warn(
            warnings,
            "table_positions_generated",
            "One or more tables lacked positions; generated deterministic grid positions.",
            [str(_get(t, "id")) for t in raw_tables if _get(t, "position", None) is None],
        )

    out_tables: list[dict[str, Any]] = []
    for idx, t in enumerate(raw_tables):
        pos = grid_pos[idx] if missing_pos else _get(t, "position")
        out_tables.append(
            {
                "id": str(_get(t, "id")),
                "label": str(_get(t, "label", _get(t, "id"))),
                "seats": int(_get(t, "seats", 0)),
                "tags": [str(tag) for tag in (_get(t, "tags", None) or [])],
                "position": {"x": float(_get(pos, "x", 0.0)), "y": float(_get(pos, "y", 0.0))},
            }
        )

    total_seats = sum(t["seats"] for t in out_tables)
    if buffer_seats > total_seats:
        _warn(
            warnings,
            "buffer_exceeds_seats",
            f"bufferSeats ({buffer_seats}) exceeds total table seats ({total_seats}).",
            [],
        )

    # --- 4. Constraints (keep_apart, feud; map legacy dispute -> feud) ------
    raw_constraints = list(_get(event, "constraints", None) or [])
    out_constraints: list[dict[str, Any]] = []
    for con in raw_constraints:
        cid = str(_get(con, "id", ""))
        ctype = str(_get(con, "type", "")).strip().lower()
        if ctype == "dispute":
            _warn(
                warnings,
                "legacy_constraint_type",
                f"Constraint {cid} used legacy type 'dispute'; mapped to 'feud'.",
                [cid],
            )
            ctype = "feud"
        elif ctype not in {"keep_apart", "feud"}:
            _warn(
                warnings,
                "constraint_dropped",
                f"Constraint {cid} has unsupported type {ctype!r}; dropped.",
                [cid],
            )
            continue

        raw_mids = _get(con, "memberIds", None)
        if raw_mids is None and hasattr(con, "member_ids"):
            raw_mids = getattr(con, "member_ids")
        mids = [str(m) for m in (raw_mids or [])]
        if len(mids) != 2 or mids[0] == mids[1]:
            _warn(
                warnings,
                "constraint_dropped",
                f"Constraint {cid} must reference 2 distinct guests; dropped.",
                [cid, *mids],
            )
            continue
        if mids[0] not in seatable_ids or mids[1] not in seatable_ids:
            _warn(
                warnings,
                "constraint_dropped",
                f"Constraint {cid} references excluded/unknown guest(s); dropped.",
                [cid, *mids],
            )
            continue
        out_constraints.append({"id": cid, "type": ctype, "memberIds": mids})

    out_constraints.sort(key=lambda c: c["id"])

    # --- 5. Pinned assignments (filter unknown guests; solver checks tables)
    out_pins: list[dict[str, str]] = []
    for pin in pinned_assignments or []:
        gid = str(_get(pin, "guestId", ""))
        tid = str(_get(pin, "tableId", ""))
        if gid not in seatable_ids:
            _warn(
                warnings,
                "pin_dropped_unknown_guest",
                f"Pin for unknown/excluded guest {gid} dropped.",
                [gid],
            )
            continue
        out_pins.append({"guestId": gid, "tableId": tid})
    out_pins.sort(key=lambda p: (p["guestId"], p["tableId"]))

    problem = {
        "eventId": event_id,
        "revision": revision,
        "version": 1,
        "settings": {
            "seniorAge": resolved_senior_age,
            "bufferSeats": buffer_seats,
        },
        "params": {
            "timeLimitSec": int(time_limit_sec),
            "seed": int(seed),
        },
        "tables": out_tables,
        "guests": out_guests,
        "clusters": out_clusters,
        "constraints": out_constraints,
        "pinnedAssignments": out_pins,
    }

    validate_problem_input(problem)
    return BuildResult(problem=problem, warnings=warnings)
