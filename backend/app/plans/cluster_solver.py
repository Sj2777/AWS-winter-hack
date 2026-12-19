"""Cluster-as-unit CP-SAT seating solver (RS-2 / RS-3).

Places each cluster atomically at a single table using boolean decision
variables ``x[c][t]``. Reuses the objective weight scale from
``backend/app/plans/generator.py``.

Notes:
- "Seniors near family" and "child with an adult" are satisfied by construction
  because every cluster is seated together at one table (no extra variables).
- Oversized clusters (larger than the largest table's capacity) are NOT split
  here; they are left unseated with reason code ``cluster_larger_than_table``.
  RS-4 implements oversized-cluster splitting.
- Effective cluster needs:
    * wheelchair = cluster.needs.wheelchair OR any member.wheelchair
    * elders     = cluster.needs.elders OR any member.age >= settings.seniorAge
    * kids       = cluster.needs.kids
- Hard pins (``pinnedAssignments`` and ``cluster.pinnedTableId``) are fixed
  before CP-SAT and greedy run, so neither path can unpin a valid pin.
  Pinned guests are exempt from the buffer policy (still consume physical seats).
- Legacy per-guest fields (language/community/womenizer) are ignored if present
  and noted once in ``stats.notes``.
"""

from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from ortools.sat.python import cp_model

from .buffer import buffer_share

# Reuse existing weight scale from generator.py
_MAX_GUESTS = 1_000
_W_UNSEATED_NORMAL = 1_000_000
_W_UNSEATED_LOW = 500
# Priority dominance guard: one normal guest strictly outweighs ALL low guests combined.
assert _W_UNSEATED_NORMAL > _MAX_GUESTS * _W_UNSEATED_LOW

_W_ACCESS_MISSING = 100_000
_W_SENIOR_COLD = 50_000
_W_KIDS_NO_TAG = 10_000  # clearly below _W_SENIOR_COLD (50_000)
_W_FEUD_SAME_TABLE = 5_000
_W_TABLE_USED = 8
_W_ONE_EMPTY_SEAT = 3

_DEFAULT_TIME_LIMIT_SEC = 15.0
_MAX_TIME_LIMIT_SEC = 20.0

_LEGACY_GUEST_FIELDS = frozenset({"languages", "community", "womenizer", "isWomenizer", "is_womenizer"})


@dataclass(frozen=True)
class _Cluster:
    cid: str
    member_ids: tuple[str, ...]
    size: int
    normal_count: int
    low_count: int
    wheelchair: bool
    elders: bool
    kids: bool
    pinned_table_id: str | None


@dataclass(frozen=True)
class _Table:
    tid: str
    seats: int
    normal_cap: int
    tags: frozenset[str]


@dataclass
class _FixedState:
    """Pre-resolved pin assignments shared by CP-SAT, hint, and greedy fallback."""

    fixed_cluster_table: dict[int, int]  # c_idx -> t_idx (whole cluster pinned)
    fixed_cluster_unseated: dict[int, str]  # c_idx -> reason (pin_exceeds_capacity)
    fixed_guest_table: dict[str, int]  # guest_id -> t_idx (pins_span_tables only)
    fixed_guest_unseated: dict[str, str]  # guest_id -> reason (pins_span_tables only)
    cluster_splits: list[str]
    pinned_used_by_table: list[int]  # physical seats consumed by fixed pins at each table
    notes: list[str]


def _resolve_time_limit_sec(params: dict[str, Any], override: float | None) -> float:
    if override is not None:
        return max(0.05, float(override))
    env_raw = os.environ.get("SOLVER_TIME_LIMIT_SEC")
    env_limit = _DEFAULT_TIME_LIMIT_SEC
    if env_raw:
        try:
            env_limit = float(env_raw)
        except ValueError:
            env_limit = _DEFAULT_TIME_LIMIT_SEC
    env_limit = min(max(1.0, env_limit), _MAX_TIME_LIMIT_SEC)
    requested = params.get("timeLimitSec")
    if requested is not None:
        return min(max(1.0, float(requested)), env_limit)
    return env_limit


def _resolve_workers(override: int | None) -> int:
    if override is not None:
        return min(8, max(1, int(override)))
    try:
        workers = int(os.environ.get("SOLVER_WORKERS", "1"))
    except ValueError:
        workers = 1
    return min(8, max(1, workers))


def _prepare(
    problem: dict[str, Any],
) -> tuple[
    list[_Cluster],
    list[_Table],
    dict[str, dict[str, Any]],
    list[tuple[int, int]],
    list[tuple[int, int]],
    _FixedState,
]:
    """Parse and deterministically sort clusters, tables, constraints, and pins."""
    settings = problem.get("settings") or {}
    senior_age = int(settings.get("seniorAge") or 60)
    buf_seats = int(settings.get("bufferSeats") or 0)

    raw_tables = list(problem.get("tables") or [])
    # Compute buffer shares in problem order BEFORE sorting tables by id.
    buf_shares = buffer_share(raw_tables, buf_seats)
    tables = [
        _Table(
            tid=str(t["id"]),
            seats=max(0, int(t.get("seats", 0))),
            normal_cap=max(0, max(0, int(t.get("seats", 0))) - buf_shares.get(str(t["id"]), 0)),
            tags=frozenset(t.get("tags") or []),
        )
        for t in sorted(raw_tables, key=lambda t: str(t["id"]))
    ]
    tidx_by_id = {t.tid: idx for idx, t in enumerate(tables)}

    guest_by_id: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    saw_legacy = False
    for g in problem.get("guests") or []:
        gid = str(g["id"])
        guest_by_id[gid] = g
        if not saw_legacy and any(k in g and g[k] for k in _LEGACY_GUEST_FIELDS):
            saw_legacy = True
    if saw_legacy:
        notes.append("Ignored legacy per-guest fields (language/community/womenizer) in cluster solver.")

    raw_clusters = sorted(problem.get("clusters") or [], key=lambda c: str(c["id"]))
    clusters: list[_Cluster] = []
    guest_to_cidx: dict[str, int] = {}
    for cidx, c in enumerate(raw_clusters):
        cid = str(c["id"])
        mids = tuple(sorted(str(m) for m in (c.get("memberIds") or [])))
        needs = c.get("needs") or {}
        normal_count = sum(
            1 for m in mids if guest_by_id.get(m, {}).get("priority", "normal") == "normal"
        )
        low_count = len(mids) - normal_count
        wc = bool(needs.get("wheelchair")) or any(
            bool(guest_by_id.get(m, {}).get("wheelchair")) for m in mids
        )
        elders = bool(needs.get("elders")) or any(
            int(guest_by_id.get(m, {}).get("age", 0)) >= senior_age for m in mids
        )
        kids = bool(needs.get("kids"))
        pinned_tid = c.get("pinnedTableId")
        clusters.append(
            _Cluster(
                cid=cid,
                member_ids=mids,
                size=len(mids),
                normal_count=normal_count,
                low_count=low_count,
                wheelchair=wc,
                elders=elders,
                kids=kids,
                pinned_table_id=str(pinned_tid) if pinned_tid is not None else None,
            )
        )
        for m in mids:
            guest_to_cidx[m] = cidx

    keep_apart_set: set[tuple[int, int]] = set()
    feud_set: set[tuple[int, int]] = set()
    for con in problem.get("constraints") or []:
        ctype = str(con.get("type") or "")
        mids = [str(m) for m in (con.get("memberIds") or [])]
        if len(mids) != 2:
            continue
        a, b = mids
        if a not in guest_to_cidx or b not in guest_to_cidx:
            continue
        ca, cb = guest_to_cidx[a], guest_to_cidx[b]
        if ctype == "keep_apart":
            if ca == cb:
                notes.append(
                    f"keep_apart_inside_cluster: {a} and {b} share cluster {clusters[ca].cid}."
                )
            else:
                keep_apart_set.add((min(ca, cb), max(ca, cb)))
        elif ctype == "feud":
            if ca != cb:
                feud_set.add((min(ca, cb), max(ca, cb)))

    fixed = _resolve_pins(problem, clusters, tables, tidx_by_id, guest_to_cidx, notes)
    return clusters, tables, guest_by_id, sorted(keep_apart_set), sorted(feud_set), fixed


def _resolve_pins(
    problem: dict[str, Any],
    clusters: list[_Cluster],
    tables: list[_Table],
    tidx_by_id: dict[str, int],
    guest_to_cidx: dict[str, int],
    notes: list[str],
) -> _FixedState:
    """Resolve hard ``pinnedAssignments`` and ``cluster.pinnedTableId``.

    Rules:
    - Unknown guest or table ids are ignored with a ``pin_unknown_id`` note.
    - When all pinned members of a cluster agree on one table (or the cluster
      has ``pinnedTableId``), the whole cluster is pinned to that table.
    - Pinned guests are exempt from the buffer cap; they only consume physical
      table capacity. If a pin cannot fit, it is left unseated with
      ``pin_exceeds_capacity`` (never silently moved).
    - PROVISIONAL (RS-4 finishes multi-table splitting): when members of one
      cluster are pinned to DIFFERENT tables, honour each valid pin per guest,
      record the cluster id in ``stats.clusterSplits``, add ``pins_span_tables``
      to ``stats.notes``, and seat unpinned members at one of the cluster's
      pinned tables if capacity allows (else ``no_seat_at_pinned_table``).
    """
    fixed_cluster_table: dict[int, int] = {}
    fixed_cluster_unseated: dict[int, str] = {}
    fixed_guest_table: dict[str, int] = {}
    fixed_guest_unseated: dict[str, str] = {}
    cluster_splits: list[str] = []
    pinned_used = [0] * len(tables)

    # Collect valid per-guest pins grouped by cluster.
    guest_pins_by_cluster: dict[int, dict[str, str]] = defaultdict(dict)
    for pin in problem.get("pinnedAssignments") or []:
        gid = str(pin.get("guestId") or "")
        tid = str(pin.get("tableId") or "")
        if gid not in guest_to_cidx or tid not in tidx_by_id:
            notes.append(f"pin_unknown_id: guest={gid} table={tid}")
            continue
        guest_pins_by_cluster[guest_to_cidx[gid]][gid] = tid

    # Also validate cluster.pinnedTableId.
    cluster_pin_tid: dict[int, str] = {}
    for cidx, c in enumerate(clusters):
        if c.pinned_table_id is None:
            continue
        if c.pinned_table_id not in tidx_by_id:
            notes.append(f"pin_unknown_id: cluster={c.cid} table={c.pinned_table_id}")
            continue
        cluster_pin_tid[cidx] = c.pinned_table_id

    # Process pinned clusters deterministically in sorted cluster-id order.
    for cidx, c in enumerate(clusters):
        g_pins = guest_pins_by_cluster.get(cidx, {})
        c_tid = cluster_pin_tid.get(cidx)
        if not g_pins and c_tid is None:
            continue

        target_tids = set(g_pins.values())
        if c_tid is not None:
            target_tids.add(c_tid)

        if len(target_tids) == 1:
            # Whole cluster agrees on a single pinned table.
            tid = next(iter(target_tids))
            tidx = tidx_by_id[tid]
            if pinned_used[tidx] + c.size <= tables[tidx].seats:
                fixed_cluster_table[cidx] = tidx
                pinned_used[tidx] += c.size
            else:
                fixed_cluster_unseated[cidx] = (
                    f"pin_exceeds_capacity: cluster {c.cid} cannot fit at table {tid}"
                )
                notes.append(fixed_cluster_unseated[cidx])
        else:
            # PROVISIONAL: members of one cluster pinned to different tables.
            notes.append(f"pins_span_tables: cluster {c.cid} pinned across {sorted(target_tids)}.")
            placed_tids: list[str] = []
            for gid in sorted(g_pins):
                tid = g_pins[gid]
                tidx = tidx_by_id[tid]
                if pinned_used[tidx] + 1 <= tables[tidx].seats:
                    fixed_guest_table[gid] = tidx
                    pinned_used[tidx] += 1
                    if tid not in placed_tids:
                        placed_tids.append(tid)
                else:
                    fixed_guest_unseated[gid] = (
                        f"pin_exceeds_capacity: guest {gid} (cluster {c.cid}) cannot fit at table {tid}"
                    )
                    notes.append(fixed_guest_unseated[gid])

            candidate_tids = sorted(set(placed_tids) | target_tids)
            for gid in c.member_ids:
                if gid in fixed_guest_table or gid in fixed_guest_unseated:
                    continue
                placed = False
                for tid in candidate_tids:
                    tidx = tidx_by_id[tid]
                    if pinned_used[tidx] + 1 <= tables[tidx].seats:
                        fixed_guest_table[gid] = tidx
                        pinned_used[tidx] += 1
                        if tid not in placed_tids:
                            placed_tids.append(tid)
                        placed = True
                        break
                if not placed:
                    fixed_guest_unseated[gid] = f"no_seat_at_pinned_table:{c.cid}"

            if len(set(placed_tids)) > 1:
                cluster_splits.append(c.cid)

    return _FixedState(
        fixed_cluster_table=fixed_cluster_table,
        fixed_cluster_unseated=fixed_cluster_unseated,
        fixed_guest_table=fixed_guest_table,
        fixed_guest_unseated=fixed_guest_unseated,
        cluster_splits=cluster_splits,
        pinned_used_by_table=pinned_used,
        notes=notes,
    )


def _score_assignment(
    placement: list[int | None],
    clusters: list[_Cluster],
    tables: list[_Table],
    feud_pairs: list[tuple[int, int]],
    fixed: _FixedState,
) -> int:
    """Single objective function shared by CP-SAT evaluation and greedy fallback."""
    score = 0
    table_occ = list(fixed.pinned_used_by_table)
    table_used = [occ > 0 for occ in table_occ]

    for c_idx, t_idx in enumerate(placement):
        c = clusters[c_idx]
        if c_idx in fixed.fixed_cluster_table or c_idx in fixed.fixed_cluster_unseated:
            continue
        if any(m in fixed.fixed_guest_table or m in fixed.fixed_guest_unseated for m in c.member_ids):
            continue
        if t_idx is None:
            score += _W_UNSEATED_NORMAL * c.normal_count
            score += _W_UNSEATED_LOW * c.low_count
        else:
            t = tables[t_idx]
            table_occ[t_idx] += c.size
            table_used[t_idx] = True
            if c.wheelchair and "accessible" not in t.tags:
                score += _W_ACCESS_MISSING
            if c.elders and "warm" not in t.tags:
                score += _W_SENIOR_COLD
            if c.kids and "kids" not in t.tags:
                score += _W_KIDS_NO_TAG

    for ca, cb in feud_pairs:
        ta = fixed.fixed_cluster_table.get(ca, placement[ca])
        tb = fixed.fixed_cluster_table.get(cb, placement[cb])
        if ta is not None and ta == tb:
            score += _W_FEUD_SAME_TABLE

    for t_idx, used in enumerate(table_used):
        if used:
            score += _W_TABLE_USED
            if tables[t_idx].seats - table_occ[t_idx] == 1:
                score += _W_ONE_EMPTY_SEAT

    return score


def _free_cluster_indices(clusters: list[_Cluster], fixed: _FixedState) -> list[int]:
    out: list[int] = []
    for cidx, c in enumerate(clusters):
        if cidx in fixed.fixed_cluster_table or cidx in fixed.fixed_cluster_unseated:
            continue
        if any(m in fixed.fixed_guest_table or m in fixed.fixed_guest_unseated for m in c.member_ids):
            continue
        out.append(cidx)
    return out


def _greedy_place_prepared(
    clusters: list[_Cluster],
    tables: list[_Table],
    keep_apart_pairs: list[tuple[int, int]],
    feud_pairs: list[tuple[int, int]],
    fixed: _FixedState,
) -> list[int | None]:
    """Deterministic first-fit-decreasing placement over non-pinned clusters."""
    num_c = len(clusters)
    num_t = len(tables)
    keep_adj: dict[int, set[int]] = defaultdict(set)
    for ca, cb in keep_apart_pairs:
        keep_adj[ca].add(cb)
        keep_adj[cb].add(ca)
    feud_adj: dict[int, set[int]] = defaultdict(set)
    for ca, cb in feud_pairs:
        feud_adj[ca].add(cb)
        feud_adj[cb].add(ca)

    placement: list[int | None] = [None] * num_c
    table_total = list(fixed.pinned_used_by_table)
    table_normal = [0] * num_t  # non-pinned normal guests only (pinned exempt from buffer)
    table_clusters: list[set[int]] = [set() for _ in range(num_t)]

    # Seed table_clusters with whole-cluster pins for keep_apart/feud awareness.
    for cidx, tidx in fixed.fixed_cluster_table.items():
        placement[cidx] = tidx
        table_clusters[tidx].add(cidx)

    # Order: normal-containing clusters first, then wheelchair, largest size, id.
    order = sorted(
        _free_cluster_indices(clusters, fixed),
        key=lambda i: (
            0 if clusters[i].normal_count > 0 else 1,
            0 if clusters[i].wheelchair else 1,
            -clusters[i].size,
            clusters[i].cid,
        ),
    )

    for c_idx in order:
        c = clusters[c_idx]
        best_t: int | None = None
        best_key: tuple[int, int, int, int, int, str] | None = None
        for t_idx, t in enumerate(tables):
            if table_total[t_idx] + c.size > t.seats:
                continue
            if table_normal[t_idx] + c.normal_count > t.normal_cap:
                continue
            if keep_adj.get(c_idx, set()) & table_clusters[t_idx]:
                continue
            feud_hits = len(feud_adj.get(c_idx, set()) & table_clusters[t_idx])
            wc_miss = 1 if c.wheelchair and "accessible" not in t.tags else 0
            warm_miss = 1 if c.elders and "warm" not in t.tags else 0
            kids_miss = 1 if c.kids and "kids" not in t.tags else 0
            rem_after = t.seats - (table_total[t_idx] + c.size)
            key = (wc_miss, warm_miss, kids_miss, feud_hits, rem_after, t.tid)
            if best_key is None or key < best_key:
                best_key = key
                best_t = t_idx
        if best_t is not None:
            placement[c_idx] = best_t
            table_total[best_t] += c.size
            table_normal[best_t] += c.normal_count
            table_clusters[best_t].add(c_idx)

    return placement


def greedy_place(problem: dict[str, Any], seed: int = 1) -> dict[str, Any]:
    """Run deterministic greedy cluster placement on a ProblemInput dict."""
    del seed
    started = time.perf_counter()
    clusters, tables, guest_by_id, keep_apart_pairs, feud_pairs, fixed = _prepare(problem)
    placement = _greedy_place_prepared(clusters, tables, keep_apart_pairs, feud_pairs, fixed)
    obj = _score_assignment(placement, clusters, tables, feud_pairs, fixed)
    return _assemble_plan(
        problem=problem,
        clusters=clusters,
        tables=tables,
        guest_by_id=guest_by_id,
        placement=placement,
        fixed=fixed,
        objective=obj,
        status="feasible",
        solver_name="greedy_fallback",
        elapsed_sec=time.perf_counter() - started,
        extra_notes=[],
    )


def _assemble_plan(
    *,
    problem: dict[str, Any],
    clusters: list[_Cluster],
    tables: list[_Table],
    guest_by_id: dict[str, dict[str, Any]],
    placement: list[int | None],
    fixed: _FixedState,
    objective: int,
    status: str,
    solver_name: str,
    elapsed_sec: float,
    extra_notes: list[str],
) -> dict[str, Any]:
    max_seats = max((t.seats for t in tables), default=0)
    max_normal_cap = max((t.normal_cap for t in tables), default=0)

    assignments: list[dict[str, Any]] = []
    unseated: list[str] = []
    unseated_reasons: dict[str, str] = {}
    oversized_ids: list[str] = []

    for c_idx, c in enumerate(clusters):
        if c_idx in fixed.fixed_cluster_unseated:
            reason = fixed.fixed_cluster_unseated[c_idx]
            for mid in c.member_ids:
                unseated.append(mid)
                unseated_reasons[mid] = reason
            continue

        if any(m in fixed.fixed_guest_table or m in fixed.fixed_guest_unseated for m in c.member_ids):
            for mid in c.member_ids:
                if mid in fixed.fixed_guest_table:
                    tid = tables[fixed.fixed_guest_table[mid]].tid
                    is_low = guest_by_id.get(mid, {}).get("priority") == "low"
                    assignments.append({"memberId": mid, "tableId": tid, "tentative": is_low})
                else:
                    unseated.append(mid)
                    unseated_reasons[mid] = fixed.fixed_guest_unseated[mid]
            continue

        t_idx = fixed.fixed_cluster_table.get(c_idx, placement[c_idx])
        if t_idx is not None:
            tid = tables[t_idx].tid
            for mid in c.member_ids:
                is_low = guest_by_id.get(mid, {}).get("priority") == "low"
                assignments.append({"memberId": mid, "tableId": tid, "tentative": is_low})
        else:
            oversized = c.size > max_seats or c.normal_count > max_normal_cap
            if oversized:
                oversized_ids.append(c.cid)
                reason = f"cluster_larger_than_table:{c.cid}"
            else:
                reason = (
                    f"no_buffer_seat:{c.cid}"
                    if c.normal_count == 0
                    else f"unseated_cluster:{c.cid}"
                )
            for mid in c.member_ids:
                unseated.append(mid)
                unseated_reasons[mid] = reason

    assignments.sort(key=lambda a: a["memberId"])
    unseated.sort()

    tables_used = len({a["tableId"] for a in assignments})
    note_parts = [f"Seated {len(assignments)} guest(s) across {tables_used} table(s)."]
    if oversized_ids:
        note_parts.append(
            f"cluster_larger_than_table: {', '.join(oversized_ids)} (splitting deferred to RS-4)."
        )
    if solver_name == "greedy_fallback":
        note_parts.append("Used greedy_fallback.")
    note_parts.extend(fixed.notes)
    note_parts.extend(extra_notes)

    return {
        "id": f"p_{secrets.token_hex(4)}",
        "eventId": str(problem.get("eventId") or "e_000000"),
        "version": int(problem.get("version") or 1),
        "basedOnRevision": int(problem.get("revision") or 0),
        "stale": False,
        "assignments": assignments,
        "unseated": unseated,
        "unseatedReasons": unseated_reasons,
        "stats": {
            "status": status,
            "objective": float(objective),
            "solveMs": max(0, int(elapsed_sec * 1000)),
            "solveTimeSec": round(elapsed_sec, 4),
            "solver": solver_name,
            "notes": " ".join(note_parts),
            "clusterSplits": sorted(fixed.cluster_splits),
        },
    }


def solve_problem(
    problem: dict[str, Any],
    *,
    seed: int = 1,
    time_limit_sec: float | None = None,
    workers: int | None = None,
) -> dict[str, Any]:
    """Solve a redesign ProblemInput dict using cluster-as-unit CP-SAT."""
    started = time.perf_counter()
    params = problem.get("params") or {}
    limit = _resolve_time_limit_sec(params, time_limit_sec)
    num_workers = _resolve_workers(workers)
    clusters, tables, guest_by_id, keep_apart_pairs, feud_pairs, fixed = _prepare(problem)
    extra_notes: list[str] = []

    num_c = len(clusters)
    num_t = len(tables)
    free_indices = _free_cluster_indices(clusters, fixed)
    free_set = set(free_indices)

    if num_c == 0 or num_t == 0 or not free_indices:
        placement: list[int | None] = [
            fixed.fixed_cluster_table.get(i) for i in range(num_c)
        ]
        obj = _score_assignment(placement, clusters, tables, feud_pairs, fixed)
        return _assemble_plan(
            problem=problem,
            clusters=clusters,
            tables=tables,
            guest_by_id=guest_by_id,
            placement=placement,
            fixed=fixed,
            objective=obj,
            status="optimal",
            solver_name="cpsat",
            elapsed_sec=time.perf_counter() - started,
            extra_notes=extra_notes,
        )

    # Greedy warm-start + fallback candidate (honours all fixed pins)
    greedy_placement = _greedy_place_prepared(clusters, tables, keep_apart_pairs, feud_pairs, fixed)
    greedy_obj = _score_assignment(greedy_placement, clusters, tables, feud_pairs, fixed)

    model = cp_model.CpModel()
    x: list[list[cp_model.IntVar | None]] = [[None] * num_t for _ in range(num_c)]
    u: dict[int, cp_model.IntVar] = {}
    obj_terms: list[cp_model.LinearExpr] = []

    for c_idx in free_indices:
        c = clusters[c_idx]
        u_var = model.new_bool_var(f"u_{c_idx}")
        u[c_idx] = u_var
        eligible_vars: list[cp_model.IntVar] = []
        for t_idx, t in enumerate(tables):
            avail_physical = t.seats - fixed.pinned_used_by_table[t_idx]
            if c.size <= avail_physical and c.normal_count <= t.normal_cap:
                xv = model.new_bool_var(f"x_{c_idx}_{t_idx}")
                x[c_idx][t_idx] = xv
                eligible_vars.append(xv)
                if c.wheelchair and "accessible" not in t.tags:
                    obj_terms.append(_W_ACCESS_MISSING * xv)
                if c.elders and "warm" not in t.tags:
                    obj_terms.append(_W_SENIOR_COLD * xv)
                if c.kids and "kids" not in t.tags:
                    obj_terms.append(_W_KIDS_NO_TAG * xv)
        model.add(sum(eligible_vars) + u_var == 1)

        if c.normal_count > 0:
            obj_terms.append(_W_UNSEATED_NORMAL * c.normal_count * u_var)
        if c.low_count > 0:
            obj_terms.append(_W_UNSEATED_LOW * c.low_count * u_var)

    # Table capacity (total incl. pins + non-pinned normal buffer limit), table-used, one-empty-seat
    for t_idx, t in enumerate(tables):
        pinned_occ = fixed.pinned_used_by_table[t_idx]
        t_vars = [x[c_idx][t_idx] for c_idx in free_indices if x[c_idx][t_idx] is not None]
        if not t_vars:
            continue
        free_occ_expr = sum(
            clusters[c_idx].size * x[c_idx][t_idx]  # type: ignore[operator]
            for c_idx in free_indices
            if x[c_idx][t_idx] is not None
        )
        norm_expr = sum(
            clusters[c_idx].normal_count * x[c_idx][t_idx]  # type: ignore[operator]
            for c_idx in free_indices
            if x[c_idx][t_idx] is not None
        )
        model.add(pinned_occ + free_occ_expr <= t.seats)
        model.add(norm_expr <= t.normal_cap)

        used = model.new_bool_var(f"used_{t_idx}")
        if pinned_occ > 0:
            model.add(used == 1)
        else:
            model.add(sum(t_vars) >= used)
            model.add(sum(t_vars) <= len(t_vars) * used)
        obj_terms.append(_W_TABLE_USED * used)

        one_empty = model.new_bool_var(f"one_empty_{t_idx}")
        model.add(t.seats - (pinned_occ + free_occ_expr) == 1).only_enforce_if(one_empty)
        model.add(t.seats - (pinned_occ + free_occ_expr) != 1).only_enforce_if(one_empty.Not())
        obj_terms.append(_W_ONE_EMPTY_SEAT * one_empty)

    # keep_apart across different clusters (hard), including against pinned clusters
    for ca, cb in keep_apart_pairs:
        ca_pin = fixed.fixed_cluster_table.get(ca)
        cb_pin = fixed.fixed_cluster_table.get(cb)
        if ca in free_set and cb in free_set:
            for t_idx in range(num_t):
                va, vb = x[ca][t_idx], x[cb][t_idx]
                if va is not None and vb is not None:
                    model.add(va + vb <= 1)
        elif ca in free_set and cb_pin is not None:
            va = x[ca][cb_pin]
            if va is not None:
                model.add(va == 0)
        elif cb in free_set and ca_pin is not None:
            vb = x[cb][ca_pin]
            if vb is not None:
                model.add(vb == 0)

    # feud across different clusters (soft), including against pinned clusters
    for p_idx, (ca, cb) in enumerate(feud_pairs):
        ca_pin = fixed.fixed_cluster_table.get(ca)
        cb_pin = fixed.fixed_cluster_table.get(cb)
        if ca in free_set and cb in free_set:
            for t_idx in range(num_t):
                va, vb = x[ca][t_idx], x[cb][t_idx]
                if va is not None and vb is not None:
                    same = model.new_bool_var(f"feud_{p_idx}_{t_idx}")
                    model.add(same >= va + vb - 1)
                    obj_terms.append(_W_FEUD_SAME_TABLE * same)
        elif ca in free_set and cb_pin is not None:
            va = x[ca][cb_pin]
            if va is not None:
                obj_terms.append(_W_FEUD_SAME_TABLE * va)
        elif cb in free_set and ca_pin is not None:
            vb = x[cb][ca_pin]
            if vb is not None:
                obj_terms.append(_W_FEUD_SAME_TABLE * vb)

    # Warm-start hint from greedy solution
    for c_idx in free_indices:
        chosen_t = greedy_placement[c_idx]
        model.add_hint(u[c_idx], int(chosen_t is None))
        for t_idx in range(num_t):
            xv = x[c_idx][t_idx]
            if xv is not None:
                model.add_hint(xv, int(t_idx == chosen_t))

    model.minimize(sum(obj_terms))

    elapsed_build = time.perf_counter() - started
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.05, limit - elapsed_build)
    solver.parameters.random_seed = int(seed)
    solver.parameters.num_search_workers = num_workers
    solve_status = solver.solve(model)

    if solve_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        cpsat_placement: list[int | None] = [
            fixed.fixed_cluster_table.get(c_idx)
            if c_idx not in free_set
            else next(
                (t_idx for t_idx in range(num_t) if x[c_idx][t_idx] is not None and solver.value(x[c_idx][t_idx])),
                None,
            )
            for c_idx in range(num_c)
        ]
        cpsat_obj = _score_assignment(cpsat_placement, clusters, tables, feud_pairs, fixed)
        if cpsat_obj <= greedy_obj:
            final_placement = cpsat_placement
            final_obj = cpsat_obj
            solver_name = "cpsat"
            status_str = "optimal" if solve_status == cp_model.OPTIMAL else "feasible"
        else:
            final_placement = greedy_placement
            final_obj = greedy_obj
            solver_name = "greedy_fallback"
            status_str = "feasible"
            extra_notes.append("Greedy plan scored better than CP-SAT plan.")
    else:
        final_placement = greedy_placement
        final_obj = greedy_obj
        solver_name = "greedy_fallback"
        status_str = "timeout" if solve_status == cp_model.UNKNOWN else "feasible"
        extra_notes.append(f"CP-SAT returned {solver.status_name(solve_status)}; fell back to greedy.")

    return _assemble_plan(
        problem=problem,
        clusters=clusters,
        tables=tables,
        guest_by_id=guest_by_id,
        placement=final_placement,
        fixed=fixed,
        objective=final_obj,
        status=status_str,
        solver_name=solver_name,
        elapsed_sec=time.perf_counter() - started,
        extra_notes=extra_notes,
    )
