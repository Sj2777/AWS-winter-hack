"""Cluster-as-unit CP-SAT seating solver (RS-2).

Places each cluster atomically at a single table using boolean decision
variables ``x[c][t]``. Reuses the objective weight scale from
``backend/app/plans/generator.py``.

Notes:
- "Seniors near family" and "child with an adult" are satisfied by construction
  because every cluster is seated together at one table (no extra variables).
- Oversized clusters (larger than the largest table's capacity) are NOT split
  here; they are left unseated with reason code ``cluster_larger_than_table``.
  RS-4 implements oversized-cluster splitting.
- Hard pins (``pinnedAssignments`` / ``pinnedTableId``) and ``kids`` tag
  preferences are deferred to RS-3.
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
_W_UNSEATED_NORMAL = 1_000_000
_W_UNSEATED_LOW = 1_000
_W_ACCESS_MISSING = 100_000
_W_SENIOR_COLD = 50_000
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


@dataclass(frozen=True)
class _Table:
    tid: str
    seats: int
    normal_cap: int
    tags: frozenset[str]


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
    list[str],
]:
    """Parse and deterministically sort clusters, tables, and constraints."""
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
        clusters.append(
            _Cluster(
                cid=cid,
                member_ids=mids,
                size=len(mids),
                normal_count=normal_count,
                low_count=low_count,
                wheelchair=wc,
                elders=elders,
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

    return clusters, tables, guest_by_id, sorted(keep_apart_set), sorted(feud_set), notes


def _score_assignment(
    placement: list[int | None],
    clusters: list[_Cluster],
    tables: list[_Table],
    feud_pairs: list[tuple[int, int]],
) -> int:
    """Single objective function shared by CP-SAT evaluation and greedy fallback."""
    score = 0
    table_occ = [0] * len(tables)
    table_used = [False] * len(tables)

    for c_idx, t_idx in enumerate(placement):
        c = clusters[c_idx]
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

    for ca, cb in feud_pairs:
        ta, tb = placement[ca], placement[cb]
        if ta is not None and ta == tb:
            score += _W_FEUD_SAME_TABLE

    for t_idx, used in enumerate(table_used):
        if used:
            score += _W_TABLE_USED
            if tables[t_idx].seats - table_occ[t_idx] == 1:
                score += _W_ONE_EMPTY_SEAT

    return score


def _greedy_place_prepared(
    clusters: list[_Cluster],
    tables: list[_Table],
    keep_apart_pairs: list[tuple[int, int]],
    feud_pairs: list[tuple[int, int]],
) -> list[int | None]:
    """Deterministic first-fit-decreasing placement over clusters."""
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
    table_total = [0] * num_t
    table_normal = [0] * num_t
    table_clusters: list[set[int]] = [set() for _ in range(num_t)]

    # Order: normal-containing clusters first, then wheelchair, largest size, id.
    order = sorted(
        range(num_c),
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
        best_key: tuple[int, int, int, int, str] | None = None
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
            rem_after = t.seats - (table_total[t_idx] + c.size)
            key = (wc_miss, warm_miss, feud_hits, rem_after, t.tid)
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
    clusters, tables, guest_by_id, keep_apart_pairs, feud_pairs, notes = _prepare(problem)
    placement = _greedy_place_prepared(clusters, tables, keep_apart_pairs, feud_pairs)
    obj = _score_assignment(placement, clusters, tables, feud_pairs)
    return _assemble_plan(
        problem=problem,
        clusters=clusters,
        tables=tables,
        guest_by_id=guest_by_id,
        placement=placement,
        objective=obj,
        status="feasible",
        solver_name="greedy_fallback",
        elapsed_sec=time.perf_counter() - started,
        notes=notes,
    )


def _assemble_plan(
    *,
    problem: dict[str, Any],
    clusters: list[_Cluster],
    tables: list[_Table],
    guest_by_id: dict[str, dict[str, Any]],
    placement: list[int | None],
    objective: int,
    status: str,
    solver_name: str,
    elapsed_sec: float,
    notes: list[str],
) -> dict[str, Any]:
    max_seats = max((t.seats for t in tables), default=0)
    max_normal_cap = max((t.normal_cap for t in tables), default=0)

    assignments: list[dict[str, Any]] = []
    unseated: list[str] = []
    unseated_reasons: dict[str, str] = {}
    oversized_ids: list[str] = []

    for c_idx, c in enumerate(clusters):
        t_idx = placement[c_idx]
        if t_idx is not None:
            tid = tables[t_idx].tid
            for mid in c.member_ids:
                is_low = guest_by_id.get(mid, {}).get("priority") == "low"
                assignments.append(
                    {"memberId": mid, "tableId": tid, "tentative": is_low}
                )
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
    note_parts.extend(notes)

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
            "clusterSplits": [],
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
    clusters, tables, guest_by_id, keep_apart_pairs, feud_pairs, notes = _prepare(problem)

    num_c = len(clusters)
    num_t = len(tables)
    if num_c == 0 or num_t == 0:
        placement: list[int | None] = [None] * num_c
        obj = _score_assignment(placement, clusters, tables, feud_pairs)
        return _assemble_plan(
            problem=problem,
            clusters=clusters,
            tables=tables,
            guest_by_id=guest_by_id,
            placement=placement,
            objective=obj,
            status="optimal" if num_c == 0 else "feasible",
            solver_name="cpsat",
            elapsed_sec=time.perf_counter() - started,
            notes=notes,
        )

    # Greedy warm-start + fallback candidate
    greedy_placement = _greedy_place_prepared(clusters, tables, keep_apart_pairs, feud_pairs)
    greedy_obj = _score_assignment(greedy_placement, clusters, tables, feud_pairs)

    model = cp_model.CpModel()
    x: list[list[cp_model.IntVar | None]] = [[None] * num_t for _ in range(num_c)]
    u: list[cp_model.IntVar] = []
    obj_terms: list[cp_model.LinearExpr] = []

    for c_idx, c in enumerate(clusters):
        u_var = model.new_bool_var(f"u_{c_idx}")
        u.append(u_var)
        eligible_vars: list[cp_model.IntVar] = []
        for t_idx, t in enumerate(tables):
            if c.size <= t.seats and c.normal_count <= t.normal_cap:
                xv = model.new_bool_var(f"x_{c_idx}_{t_idx}")
                x[c_idx][t_idx] = xv
                eligible_vars.append(xv)
                if c.wheelchair and "accessible" not in t.tags:
                    obj_terms.append(_W_ACCESS_MISSING * xv)
                if c.elders and "warm" not in t.tags:
                    obj_terms.append(_W_SENIOR_COLD * xv)
        model.add(sum(eligible_vars) + u_var == 1)

        if c.normal_count > 0:
            obj_terms.append(_W_UNSEATED_NORMAL * c.normal_count * u_var)
        if c.low_count > 0:
            obj_terms.append(_W_UNSEATED_LOW * c.low_count * u_var)

    # Table capacity (total + normal buffer limit), table-used, one-empty-seat
    for t_idx, t in enumerate(tables):
        t_vars = [x[c_idx][t_idx] for c_idx in range(num_c) if x[c_idx][t_idx] is not None]
        if not t_vars:
            continue
        occ_expr = sum(
            clusters[c_idx].size * x[c_idx][t_idx]  # type: ignore[operator]
            for c_idx in range(num_c)
            if x[c_idx][t_idx] is not None
        )
        norm_expr = sum(
            clusters[c_idx].normal_count * x[c_idx][t_idx]  # type: ignore[operator]
            for c_idx in range(num_c)
            if x[c_idx][t_idx] is not None
        )
        model.add(occ_expr <= t.seats)
        model.add(norm_expr <= t.normal_cap)

        used = model.new_bool_var(f"used_{t_idx}")
        model.add(sum(t_vars) >= used)
        model.add(sum(t_vars) <= len(t_vars) * used)
        obj_terms.append(_W_TABLE_USED * used)

        one_empty = model.new_bool_var(f"one_empty_{t_idx}")
        model.add(t.seats - occ_expr == 1).only_enforce_if(one_empty)
        model.add(t.seats - occ_expr != 1).only_enforce_if(one_empty.Not())
        obj_terms.append(_W_ONE_EMPTY_SEAT * one_empty)

    # keep_apart across different clusters (hard)
    for ca, cb in keep_apart_pairs:
        for t_idx in range(num_t):
            va, vb = x[ca][t_idx], x[cb][t_idx]
            if va is not None and vb is not None:
                model.add(va + vb <= 1)

    # feud across different clusters (soft)
    for p_idx, (ca, cb) in enumerate(feud_pairs):
        for t_idx in range(num_t):
            va, vb = x[ca][t_idx], x[cb][t_idx]
            if va is not None and vb is not None:
                same = model.new_bool_var(f"feud_{p_idx}_{t_idx}")
                model.add(same >= va + vb - 1)
                obj_terms.append(_W_FEUD_SAME_TABLE * same)

    # Warm-start hint from greedy solution
    for c_idx, chosen_t in enumerate(greedy_placement):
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
            next(
                (t_idx for t_idx in range(num_t) if x[c_idx][t_idx] is not None and solver.value(x[c_idx][t_idx])),
                None,
            )
            for c_idx in range(num_c)
        ]
        cpsat_obj = _score_assignment(cpsat_placement, clusters, tables, feud_pairs)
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
            notes.append("Greedy plan scored better than CP-SAT plan.")
    else:
        final_placement = greedy_placement
        final_obj = greedy_obj
        solver_name = "greedy_fallback"
        status_str = "timeout" if solve_status == cp_model.UNKNOWN else "feasible"
        notes.append(f"CP-SAT returned {solver.status_name(solve_status)}; fell back to greedy.")

    return _assemble_plan(
        problem=problem,
        clusters=clusters,
        tables=tables,
        guest_by_id=guest_by_id,
        placement=final_placement,
        objective=final_obj,
        status=status_str,
        solver_name=solver_name,
        elapsed_sec=time.perf_counter() - started,
        notes=notes,
    )
