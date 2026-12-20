"""Cluster-as-unit CP-SAT seating solver (RS-2 / RS-3 / RS-4).

Places each non-oversized cluster atomically at a single table using boolean
decision variables ``x[c][t]``. Oversized clusters (no single table satisfies
``size <= seats`` AND ``normalCount <= seats - bufferShare``) are split into
the fewest parts possible using integer counts ``nN[c][t]`` / ``nL[c][t]``,
preferring a star of neighbouring tables around an anchor table.

Notes:
- "Seniors near family" and "child with an adult" are satisfied by construction
  for whole clusters (no extra variables).
- Effective cluster needs:
    * wheelchair = cluster.needs.wheelchair OR any member.wheelchair
    * elders     = cluster.needs.elders OR any member.age >= settings.seniorAge
    * kids       = cluster.needs.kids
- Hard pins (``pinnedAssignments`` and ``cluster.pinnedTableId``) are fixed
  before CP-SAT and greedy run, so neither path can unpin a valid pin.
  Pinned guests are exempt from the buffer policy (still consume physical seats).
- When an oversized cluster splits, member-to-part assignment is deterministic
  post-processing (no extra variables): within each priority bucket (normal,
  low), wheelchair members fill accessible tables first, seniors fill warm
  tables, kids fill kids tables, then remaining members fill remaining quotas
  in sorted guest-id / table-id order.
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
from .layout import table_neighbors

# Reuse existing weight scale from generator.py
_MAX_GUESTS = 1_000
_W_UNSEATED_NORMAL = 1_000_000
_W_UNSEATED_LOW = 500
# Priority dominance guard: one normal guest strictly outweighs ALL low guests combined.
assert _W_UNSEATED_NORMAL > _MAX_GUESTS * _W_UNSEATED_LOW

_W_ACCESS_MISSING = 100_000
_W_SENIOR_COLD = 50_000
_W_KIDS_NO_TAG = 10_000  # clearly below _W_SENIOR_COLD (50_000)
_W_SPLIT_PART = 20_000  # per used table beyond the first (encourages fewest parts)
_W_SPLIT_FAR = 300_000  # per non-adjacent part (soft fallback when neighbours lack capacity)
_W_FEUD_SAME_TABLE = 5_000
_W_TABLE_USED = 8
_W_ONE_EMPTY_SEAT = 3

_DEFAULT_TIME_LIMIT_SEC = 15.0
_MAX_TIME_LIMIT_SEC = 20.0
# Primary machine-independent stopping rule. On problem-input-250.json,
# gap=0.005 reached the gap stop at 1.582 det seconds and 5.098 wall seconds
# (wall/det = 3.22). To bind before the 15s wall cap on a machine 3x slower,
# D * 3.22 * 3 <= 15 requires D <= 1.55, which is below the 1.582 det seconds
# needed for this fixture's gap stop. Keep 15.0 rather than force a conflict.
# On this machine, gap=0.005 cuts the 250 solve from 8.552s to 5.098s
# with exact optimum 20200. Worst-case cost on 20200 is ~101 pts.
_DEFAULT_MAX_DET_TIME = 15.0
_DEFAULT_RELATIVE_GAP_LIMIT = 0.005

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
    pinned_used_by_table: list[int]  # physical seats consumed by fixed pins at each table
    notes: list[str]


@dataclass
class _Solution:
    """Unified placement representation for whole and split clusters."""

    whole_placement: dict[int, int | None]  # c_idx -> t_idx (for non-split free clusters)
    split_quotas: dict[int, dict[int, tuple[int, int]]]  # c_idx -> {t_idx: (n_normal, n_low)}
    split_anchors: dict[int, int | None]  # c_idx -> anchor t_idx (for star-adjacency check)


def _is_oversized(c: _Cluster, tables: list[_Table]) -> bool:
    """A cluster is oversized iff NO single table satisfies both seat and buffer caps."""
    return not any(c.size <= t.seats and c.normal_count <= t.normal_cap for t in tables)


def oversized_cluster_ids(problem: dict[str, Any]) -> list[str]:
    """Return oversized cluster ids using the solver's RS-4 definition."""
    clusters, tables, *_ = _prepare(problem)
    return sorted(c.cid for c in clusters if _is_oversized(c, tables))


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
    list[set[int]],
    dict[str, dict[str, Any]],
    int,
    list[tuple[int, int]],
    list[tuple[int, int]],
    _FixedState,
]:
    """Parse and deterministically sort clusters, tables, neighbours, constraints, and pins."""
    settings = problem.get("settings") or {}
    senior_age = int(settings.get("seniorAge") or 60)
    buf_seats = int(settings.get("bufferSeats") or 0)

    raw_tables = list(problem.get("tables") or [])
    # Compute buffer shares in problem order BEFORE sorting tables by id.
    buf_shares = buffer_share(raw_tables, buf_seats)
    raw_nbrs = table_neighbors(raw_tables)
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
    nbrs_idx: list[set[int]] = [
        {tidx_by_id[oid] for oid in raw_nbrs.get(t.tid, ()) if oid in tidx_by_id}
        for t in tables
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
                # Feuds are a strict separation rule: neither the same nor adjacent tables.
                keep_apart_set.add((min(ca, cb), max(ca, cb)))

    fixed = _resolve_pins(problem, clusters, tables, tidx_by_id, guest_to_cidx, notes)
    return (
        clusters,
        tables,
        nbrs_idx,
        guest_by_id,
        senior_age,
        sorted(keep_apart_set),
        sorted(feud_set),
        fixed,
    )


def _resolve_pins(
    problem: dict[str, Any],
    clusters: list[_Cluster],
    tables: list[_Table],
    tidx_by_id: dict[str, int],
    guest_to_cidx: dict[str, int],
    notes: list[str],
) -> _FixedState:
    """Resolve hard ``pinnedAssignments`` and ``cluster.pinnedTableId``.

    - Unknown guest or table ids are ignored with a ``pin_unknown_id`` note.
    - When all pinned members of a cluster agree on one table (or the cluster
      has ``pinnedTableId``), the whole cluster is pinned to that table (if
      it fits; otherwise left unseated with ``pin_exceeds_capacity``).
    - When members of one cluster are pinned to DIFFERENT tables (including
      re-solves of a published split plan), honour each valid pin per guest,
      record ``pins_span_tables`` in ``stats.notes``, and seat unpinned members
      at one of the cluster's pinned tables if capacity allows (else
      ``no_seat_at_pinned_table``). ``stats.clusterSplits`` is computed from
      the final per-guest assignments in ``_assemble_plan`` so both pin splits
      and oversized splits share the exact same reporting logic.
    - Pinned guests are exempt from the buffer cap; they only consume physical
      table capacity.
    """
    fixed_cluster_table: dict[int, int] = {}
    fixed_cluster_unseated: dict[int, str] = {}
    fixed_guest_table: dict[str, int] = {}
    fixed_guest_unseated: dict[str, str] = {}
    pinned_used = [0] * len(tables)

    guest_pins_by_cluster: dict[int, dict[str, str]] = defaultdict(dict)
    for pin in problem.get("pinnedAssignments") or []:
        gid = str(pin.get("guestId") or "")
        tid = str(pin.get("tableId") or "")
        if gid not in guest_to_cidx or tid not in tidx_by_id:
            notes.append(f"pin_unknown_id: guest={gid} table={tid}")
            continue
        guest_pins_by_cluster[guest_to_cidx[gid]][gid] = tid

    cluster_pin_tid: dict[int, str] = {}
    for cidx, c in enumerate(clusters):
        if c.pinned_table_id is None:
            continue
        if c.pinned_table_id not in tidx_by_id:
            notes.append(f"pin_unknown_id: cluster={c.cid} table={c.pinned_table_id}")
            continue
        cluster_pin_tid[cidx] = c.pinned_table_id

    for cidx, c in enumerate(clusters):
        g_pins = guest_pins_by_cluster.get(cidx, {})
        c_tid = cluster_pin_tid.get(cidx)
        if not g_pins and c_tid is None:
            continue

        target_tids = set(g_pins.values())
        if c_tid is not None:
            target_tids.add(c_tid)

        if len(target_tids) == 1:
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

    return _FixedState(
        fixed_cluster_table=fixed_cluster_table,
        fixed_cluster_unseated=fixed_cluster_unseated,
        fixed_guest_table=fixed_guest_table,
        fixed_guest_unseated=fixed_guest_unseated,
        pinned_used_by_table=pinned_used,
        notes=notes,
    )


def _partition_free_clusters(
    clusters: list[_Cluster],
    tables: list[_Table],
    fixed: _FixedState,
) -> tuple[list[int], list[int]]:
    """Return ``(whole_indices, split_indices)`` for non-pinned clusters."""
    whole_indices: list[int] = []
    split_indices: list[int] = []
    for cidx, c in enumerate(clusters):
        if cidx in fixed.fixed_cluster_table or cidx in fixed.fixed_cluster_unseated:
            continue
        if any(m in fixed.fixed_guest_table or m in fixed.fixed_guest_unseated for m in c.member_ids):
            continue
        if _is_oversized(c, tables):
            split_indices.append(cidx)
        else:
            whole_indices.append(cidx)
    return whole_indices, split_indices


def _cluster_tables_in_solution(
    c_idx: int,
    sol: _Solution,
    fixed: _FixedState,
) -> set[int]:
    if c_idx in fixed.fixed_cluster_table:
        return {fixed.fixed_cluster_table[c_idx]}
    if c_idx in sol.split_quotas:
        return {t_idx for t_idx, (nn, nl) in sol.split_quotas[c_idx].items() if nn + nl > 0}
    t_idx = sol.whole_placement.get(c_idx)
    return {t_idx} if t_idx is not None else set()


def _score_solution(
    sol: _Solution,
    clusters: list[_Cluster],
    tables: list[_Table],
    nbrs_idx: list[set[int]],
    feud_pairs: list[tuple[int, int]],
    fixed: _FixedState,
    whole_indices: list[int],
    split_indices: list[int],
) -> int:
    """Single objective function shared by CP-SAT evaluation and greedy fallback."""
    score = 0
    table_occ = list(fixed.pinned_used_by_table)
    table_used = [occ > 0 for occ in table_occ]

    for c_idx in whole_indices:
        c = clusters[c_idx]
        t_idx = sol.whole_placement.get(c_idx)
        if t_idx is None:
            score += _W_UNSEATED_NORMAL * c.normal_count + _W_UNSEATED_LOW * c.low_count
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

    for c_idx in split_indices:
        c = clusters[c_idx]
        quotas = sol.split_quotas.get(c_idx) or {}
        used_t = [t_idx for t_idx, (nn, nl) in quotas.items() if nn + nl > 0]
        if not used_t:
            score += _W_UNSEATED_NORMAL * c.normal_count + _W_UNSEATED_LOW * c.low_count
            continue
        for t_idx in used_t:
            nn, nl = quotas[t_idx]
            table_occ[t_idx] += nn + nl
            table_used[t_idx] = True
        if len(used_t) > 1:
            score += _W_SPLIT_PART * (len(used_t) - 1)
        anchor = sol.split_anchors.get(c_idx)
        if anchor is None or anchor not in used_t:
            anchor = min(used_t)
        near = {anchor} | nbrs_idx[anchor]
        for t_idx in used_t:
            if t_idx not in near:
                score += _W_SPLIT_FAR

    for ca, cb in feud_pairs:
        ta = _cluster_tables_in_solution(ca, sol, fixed)
        tb = _cluster_tables_in_solution(cb, sol, fixed)
        shared = ta & tb
        if shared:
            score += _W_FEUD_SAME_TABLE * len(shared)

    for t_idx, used in enumerate(table_used):
        if used:
            score += _W_TABLE_USED
            if tables[t_idx].seats - table_occ[t_idx] == 1:
                score += _W_ONE_EMPTY_SEAT

    return score


def _assign_split_members(
    c: _Cluster,
    quotas: dict[int, tuple[int, int]],
    tables: list[_Table],
    guest_by_id: dict[str, dict[str, Any]],
    senior_age: int,
) -> tuple[list[dict[str, Any]], bool]:
    """Deterministically assign cluster members to per-table ``(n_normal, n_low)`` quotas.

    Ordering within each priority bucket (normal, low):
        1. wheelchair members (placed at ``accessible`` tables first)
        2. seniors (``age >= seniorAge``; placed at ``warm`` tables first)
        3. kids (when cluster has ``kids`` flag and ``age < 18``; placed at ``kids`` tables)
        4. remaining members by guest id.
    Returns ``(assignments, wheelchair_missed_accessible)``.
    """
    normal_members = sorted(
        m for m in c.member_ids if guest_by_id.get(m, {}).get("priority", "normal") == "normal"
    )
    low_members = sorted(
        m for m in c.member_ids if guest_by_id.get(m, {}).get("priority", "normal") == "low"
    )

    def _fill_bucket(members: list[str], is_low: bool) -> tuple[list[dict[str, Any]], bool]:
        rem = {t_idx: (nl if is_low else nn) for t_idx, (nn, nl) in quotas.items()}
        t_order = sorted(t_idx for t_idx, q in rem.items() if q > 0)
        wc_list = [m for m in members if guest_by_id.get(m, {}).get("wheelchair")]
        sr_list = [
            m for m in members
            if m not in wc_list and int(guest_by_id.get(m, {}).get("age", 0)) >= senior_age
        ]
        kid_list = [
            m for m in members
            if m not in wc_list and m not in sr_list and c.kids and int(guest_by_id.get(m, {}).get("age", 0)) < 18
        ]
        rest = [m for m in members if m not in wc_list and m not in sr_list and m not in kid_list]

        out: list[dict[str, Any]] = []
        wc_missed = False

        def _pick_table(preferred_tag: str | None) -> int:
            if preferred_tag:
                for t_idx in t_order:
                    if rem[t_idx] > 0 and preferred_tag in tables[t_idx].tags:
                        return t_idx
            for t_idx in t_order:
                if rem[t_idx] > 0:
                    return t_idx
            raise RuntimeError("split quota exhausted while assigning members")

        for m in wc_list:
            t_idx = _pick_table("accessible")
            if "accessible" not in tables[t_idx].tags:
                wc_missed = True
            rem[t_idx] -= 1
            out.append({"memberId": m, "tableId": tables[t_idx].tid, "tentative": is_low})
        for m in sr_list:
            t_idx = _pick_table("warm")
            rem[t_idx] -= 1
            out.append({"memberId": m, "tableId": tables[t_idx].tid, "tentative": is_low})
        for m in kid_list:
            t_idx = _pick_table("kids")
            rem[t_idx] -= 1
            out.append({"memberId": m, "tableId": tables[t_idx].tid, "tentative": is_low})
        for m in rest:
            t_idx = _pick_table(None)
            rem[t_idx] -= 1
            out.append({"memberId": m, "tableId": tables[t_idx].tid, "tentative": is_low})
        return out, wc_missed

    a_norm, miss_n = _fill_bucket(normal_members, False)
    a_low, miss_l = _fill_bucket(low_members, True)
    return a_norm + a_low, (miss_n or miss_l)


def _split_fallback(
    *,
    problem: dict[str, Any],
    clusters: list[_Cluster],
    tables: list[_Table],
    nbrs_idx: list[set[int]],
    fixed: _FixedState,
    assignments: list[dict[str, Any]],
    unseated: list[str],
    unseated_reasons: dict[str, str],
    objective: float,
    extra_notes: list[str],
) -> float:
    """Split otherwise unseated normal clusters across a table-and-neighbour star."""
    table_idx_by_id = {t.tid: i for i, t in enumerate(tables)}
    guest_priority = {
        str(g.get("id")): str(g.get("priority") or "normal")
        for g in problem.get("guests") or []
    }
    keep_apart_pairs = {
        tuple(sorted((str(pair["memberIds"][0]), str(pair["memberIds"][1]))))
        for pair in problem.get("constraints") or []
        if pair.get("type") in {"keep_apart", "feud"} and len(pair.get("memberIds") or []) == 2
    }
    raw_neighbors = table_neighbors(raw_tables)

    used_by_table = [0] * len(tables)
    physical_used_by_table = [0] * len(tables)
    guests_by_table: list[set[str]] = [set() for _ in tables]
    for assignment in assignments:
        tid = str(assignment["tableId"])
        guest_id = str(assignment["memberId"])
        if tid in table_idx_by_id:
            tidx = table_idx_by_id[tid]
            physical_used_by_table[tidx] += 1
            if guest_priority.get(guest_id, "normal") == "normal":
                used_by_table[tidx] += 1
            guests_by_table[tidx].add(guest_id)

    unseated_set = set(unseated)
    fallback_ids: list[str] = []
    eligible = sorted(
        (
            c_idx
            for c_idx, c in enumerate(clusters)
            if c.normal_count == c.size
            and c.pinned_table_id is None
            and all(m in unseated_set for m in c.member_ids)
            and not any(
                m in fixed.fixed_guest_table or m in fixed.fixed_guest_unseated
                for m in c.member_ids
            )
        ),
        key=lambda c_idx: (-clusters[c_idx].size, clusters[c_idx].cid),
    )

    def conflicts(member_id: str, table_guests: set[str]) -> bool:
        return any(
            (member_id == a and b in table_guests)
            or (member_id == b and a in table_guests)
            for a, b in keep_apart_pairs
        )

    for c_idx in eligible:
        cluster = clusters[c_idx]
        best: tuple[tuple[int, tuple[str, ...]], dict[str, int]] | None = None
        for anchor in range(len(tables)):
            table_order = [anchor] + sorted(
                nbrs_idx[anchor],
                key=lambda tidx: tables[tidx].tid,
            )
            free = [tables[tidx].normal_cap - used_by_table[tidx] for tidx in table_order]
            physical_free = [
                tables[tidx].seats - physical_used_by_table[tidx]
                for tidx in table_order
            ]
            if (
                free[0] <= 0
                or physical_free[0] <= 0
                or sum(free) < cluster.size
            ):
                continue

            local_free = list(free)
            local_physical_free = list(physical_free)
            local_guests = [set(guests_by_table[tidx]) for tidx in table_order]
            member_table: dict[str, int] = {}
            used_tables: set[int] = set()
            for member_id in cluster.member_ids:
                for pos, tidx in enumerate(table_order):
                    if (
                        local_free[pos] <= 0
                        or local_physical_free[pos] <= 0
                        or conflicts(member_id, local_guests[pos])
                    ):
                        continue
                    member_table[member_id] = tidx
                    local_free[pos] -= 1
                    local_physical_free[pos] -= 1
                    local_guests[pos].add(member_id)
                    used_tables.add(tidx)
                    break
                else:
                    break

            if len(member_table) != cluster.size:
                continue
            if any(
                tidx not in ({anchor} | nbrs_idx[anchor])
                for tidx in used_tables
            ):
                continue
            key = (
                len(used_tables),
                tuple(tables[tidx].tid for tidx in table_order if tidx in used_tables),
            )
            if best is None or key < best[0]:
                best = (key, member_table)

        if best is None:
            continue

        member_table = best[1]
        for member_id, tidx in sorted(member_table.items()):
            assignments.append(
                {"memberId": member_id, "tableId": tables[tidx].tid, "tentative": False}
            )
            used_by_table[tidx] += 1
            physical_used_by_table[tidx] += 1
            guests_by_table[tidx].add(member_id)
            unseated_set.discard(member_id)
            unseated_reasons.pop(member_id, None)

        fallback_ids.append(cluster.cid)
        objective -= _W_UNSEATED_NORMAL * cluster.normal_count
        extra_notes.append(f"split_fallback:{cluster.cid}")

    unseated[:] = sorted(unseated_set)
    return objective


def _relocate_low_to_buffer(
    *,
    problem: dict[str, Any],
    clusters: list[_Cluster],
    tables: list[_Table],
    fixed: _FixedState,
    assignments: list[dict[str, Any]],
    unseated: list[str],
    unseated_reasons: dict[str, str],
    extra_notes: list[str],
) -> int:
    """Move seated low singleton guests from normal seats into free buffer seats."""
    if not any(
        c.normal_count > 0 and c.size > 0 and all(m in unseated for m in c.member_ids)
        for c in clusters
    ):
        return 0

    raw_tables = list(problem.get("tables") or [])
    buffer_by_id = buffer_share(
        raw_tables,
        int((problem.get("settings") or {}).get("bufferSeats") or 0),
    )
    table_idx_by_id = {t.tid: i for i, t in enumerate(tables)}
    guest_priority = {
        str(g.get("id")): str(g.get("priority") or "normal")
        for g in problem.get("guests") or []
    }
    keep_apart_pairs = {
        tuple(sorted((str(pair["memberIds"][0]), str(pair["memberIds"][1]))))
        for pair in problem.get("constraints") or []
        if pair.get("type") == "keep_apart" and len(pair.get("memberIds") or []) == 2
    }

    physical_used = [0] * len(tables)
    low_used = [0] * len(tables)
    guests_by_table: list[set[str]] = [set() for _ in tables]
    assignment_by_guest: dict[str, dict[str, Any]] = {}
    for assignment in assignments:
        guest_id = str(assignment["memberId"])
        tid = str(assignment["tableId"])
        if tid not in table_idx_by_id:
            continue
        tidx = table_idx_by_id[tid]
        physical_used[tidx] += 1
        if guest_priority.get(guest_id, "normal") == "low":
            low_used[tidx] += 1
        guests_by_table[tidx].add(guest_id)
        assignment_by_guest[guest_id] = assignment

    candidates = sorted(
        (
            c
            for c in clusters
            if c.size == 1
            and c.normal_count == 0
            and c.pinned_table_id is None
            and c.member_ids[0] in assignment_by_guest
            and c.member_ids[0] not in fixed.fixed_guest_table
            and c.member_ids[0] not in fixed.fixed_guest_unseated
        ),
        key=lambda c: c.cid,
    )
    multi_low = sorted(
        c.cid
        for c in clusters
        if c.normal_count == 0 and c.size > 1
    )
    if multi_low:
        extra_notes.append(f"low_multi_member:{','.join(multi_low)}")
    targets = sorted(
        (
            tidx
            for tidx, table in enumerate(tables)
            if buffer_by_id.get(table.tid, 0) > low_used[tidx]
            and table.seats > physical_used[tidx]
        ),
        key=lambda tidx: tables[tidx].tid,
    )

    moved = 0
    for candidate in candidates:
        guest_id = candidate.member_ids[0]
        source = assignment_by_guest[guest_id]
        source_tidx = table_idx_by_id[str(source["tableId"])]
        if low_used[source_tidx] <= buffer_by_id.get(tables[source_tidx].tid, 0):
            continue

        for target_tidx in targets:
            target_table = tables[target_tidx]
            target_tid = target_table.tid
            if low_used[target_tidx] >= buffer_by_id.get(target_tid, 0):
                continue
            if physical_used[target_tidx] >= target_table.seats:
                continue
            adjacent_tids = {target_tid, *(raw_neighbors.get(target_tid) or set())}
            nearby_guests = set().union(*(
                guests_by_table[table_idx_by_id[tid]]
                for tid in adjacent_tids
                if tid in table_idx_by_id
            ))
            if any(
                (guest_id == a and b in nearby_guests)
                or (guest_id == b and a in nearby_guests)
                for a, b in keep_apart_pairs
            ):
                continue

            source["tableId"] = target_tid
            source["tentative"] = True
            physical_used[source_tidx] -= 1
            low_used[source_tidx] -= 1
            guests_by_table[source_tidx].remove(guest_id)
            physical_used[target_tidx] += 1
            low_used[target_tidx] += 1
            guests_by_table[target_tidx].add(guest_id)
            moved += 1
            break

        if not any(
            c.normal_count > 0
            and all(m in unseated for m in c.member_ids)
            for c in clusters
        ):
            break

    if moved:
        extra_notes.append(f"low_relocated:{moved}")
    return moved


def _greedy_place_prepared(
    clusters: list[_Cluster],
    tables: list[_Table],
    nbrs_idx: list[set[int]],
    keep_apart_pairs: list[tuple[int, int]],
    feud_pairs: list[tuple[int, int]],
    fixed: _FixedState,
    whole_indices: list[int],
    split_indices: list[int],
) -> _Solution:
    """Deterministic greedy placement: oversized split clusters first, then whole FFD."""
    num_t = len(tables)
    keep_adj: dict[int, set[int]] = defaultdict(set)
    for ca, cb in keep_apart_pairs:
        keep_adj[ca].add(cb)
        keep_adj[cb].add(ca)
    feud_adj: dict[int, set[int]] = defaultdict(set)
    for ca, cb in feud_pairs:
        feud_adj[ca].add(cb)
        feud_adj[cb].add(ca)

    whole_placement: dict[int, int | None] = {i: None for i in whole_indices}
    split_quotas: dict[int, dict[int, tuple[int, int]]] = {}
    split_anchors: dict[int, int | None] = {}

    table_total = list(fixed.pinned_used_by_table)
    table_normal = [0] * num_t  # non-pinned normal guests only (pinned exempt from buffer)
    table_clusters: list[set[int]] = [set() for _ in range(num_t)]

    for cidx, tidx in fixed.fixed_cluster_table.items():
        table_clusters[tidx].add(cidx)

    def _separation_conflict(c_idx: int, t_idx: int) -> bool:
        nearby_tables = {t_idx, *nbrs_idx[t_idx]}
        nearby_clusters = set().union(*(table_clusters[nearby] for nearby in nearby_tables))
        return bool(keep_adj.get(c_idx, set()) & nearby_clusters)

    # 1. Place oversized clusters FIRST (largest first), using star adjacency around anchor.
    for c_idx in sorted(split_indices, key=lambda i: (-clusters[i].size, clusters[i].cid)):
        c = clusters[c_idx]

        def _eligible(t_idx: int) -> bool:
            return not _separation_conflict(c_idx, t_idx)

        def _free_caps(t_idx: int) -> tuple[int, int]:
            free_tot = tables[t_idx].seats - table_total[t_idx]
            free_norm = min(free_tot, tables[t_idx].normal_cap - table_normal[t_idx])
            return max(0, free_norm), max(0, free_tot)

        def _try_fill(order_t: list[int]) -> dict[int, tuple[int, int]] | None:
            rem_n = c.normal_count
            rem_l = c.low_count
            quotas: dict[int, tuple[int, int]] = {}
            for t_idx in order_t:
                if rem_n == 0 and rem_l == 0:
                    break
                if not _eligible(t_idx):
                    continue
                fn, ft = _free_caps(t_idx)
                take_n = min(rem_n, fn)
                take_l = min(rem_l, ft - take_n)
                if take_n + take_l > 0:
                    quotas[t_idx] = (take_n, take_l)
                    rem_n -= take_n
                    rem_l -= take_l
            return quotas if rem_n == 0 and rem_l == 0 else None

        # Rank anchors by wheelchair tag match, free normal cap, neighbour free cap, tid.
        anchor_candidates = sorted(
            [t_idx for t_idx in range(num_t) if _eligible(t_idx) and _free_caps(t_idx)[1] > 0],
            key=lambda t_idx: (
                0 if (not c.wheelchair or "accessible" in tables[t_idx].tags) else 1,
                -_free_caps(t_idx)[0],
                -sum(_free_caps(nt)[0] for nt in nbrs_idx[t_idx] if _eligible(nt)),
                tables[t_idx].tid,
            ),
        )

        chosen_quotas: dict[int, tuple[int, int]] | None = None
        chosen_anchor: int | None = None
        best_parts = num_t + 1

        # Pass 1: adjacent star only (anchor + neighbours).
        for anchor in anchor_candidates:
            star = [anchor] + sorted(
                [nt for nt in nbrs_idx[anchor] if _eligible(nt)],
                key=lambda nt: (-_free_caps(nt)[0], -_free_caps(nt)[1], tables[nt].tid),
            )
            q = _try_fill(star)
            if q is not None and len(q) < best_parts:
                chosen_quotas = q
                chosen_anchor = anchor
                best_parts = len(q)

        # Pass 2: soft fallback allowing non-adjacent tables if no star fits.
        if chosen_quotas is None and anchor_candidates:
            anchor = anchor_candidates[0]
            near = sorted(
                [nt for nt in nbrs_idx[anchor] if _eligible(nt)],
                key=lambda nt: (-_free_caps(nt)[0], -_free_caps(nt)[1], tables[nt].tid),
            )
            far = sorted(
                [t_idx for t_idx in range(num_t) if t_idx != anchor and t_idx not in nbrs_idx[anchor] and _eligible(t_idx)],
                key=lambda ft: (-_free_caps(ft)[0], -_free_caps(ft)[1], tables[ft].tid),
            )
            q = _try_fill([anchor] + near + far)
            if q is not None:
                chosen_quotas = q
                chosen_anchor = anchor

        if chosen_quotas is not None:
            split_quotas[c_idx] = chosen_quotas
            split_anchors[c_idx] = chosen_anchor
            for t_idx, (nn, nl) in chosen_quotas.items():
                table_total[t_idx] += nn + nl
                table_normal[t_idx] += nn
                table_clusters[t_idx].add(c_idx)
        else:
            split_quotas[c_idx] = {}
            split_anchors[c_idx] = None

    # 2. Place remaining non-oversized clusters atomically (FFD).
    order = sorted(
        whole_indices,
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
            if _separation_conflict(c_idx, t_idx):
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
            whole_placement[c_idx] = best_t
            table_total[best_t] += c.size
            table_normal[best_t] += c.normal_count
            table_clusters[best_t].add(c_idx)

    return _Solution(
        whole_placement=whole_placement,
        split_quotas=split_quotas,
        split_anchors=split_anchors,
    )


def greedy_place(problem: dict[str, Any], seed: int = 1) -> dict[str, Any]:
    """Run deterministic greedy cluster placement on a ProblemInput dict."""
    del seed
    started = time.perf_counter()
    clusters, tables, nbrs_idx, guest_by_id, senior_age, keep_apart_pairs, feud_pairs, fixed = _prepare(problem)
    whole_indices, split_indices = _partition_free_clusters(clusters, tables, fixed)
    sol = _greedy_place_prepared(
        clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices
    )
    obj = _score_solution(sol, clusters, tables, nbrs_idx, feud_pairs, fixed, whole_indices, split_indices)
    return _assemble_plan(
        problem=problem,
        clusters=clusters,
        tables=tables,
        nbrs_idx=nbrs_idx,
        guest_by_id=guest_by_id,
        senior_age=senior_age,
        sol=sol,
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
    nbrs_idx: list[set[int]],
    guest_by_id: dict[str, dict[str, Any]],
    senior_age: int,
    sol: _Solution,
    fixed: _FixedState,
    objective: int,
    status: str,
    solver_name: str,
    elapsed_sec: float,
    extra_notes: list[str],
) -> dict[str, Any]:
    tidx_by_id = {t.tid: idx for idx, t in enumerate(tables)}
    assignments: list[dict[str, Any]] = []
    unseated: list[str] = []
    unseated_reasons: dict[str, str] = {}
    oversized_unseated: list[str] = []
    split_notes: list[str] = []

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

        if c_idx in sol.split_quotas:
            quotas = {t_idx: q for t_idx, q in sol.split_quotas[c_idx].items() if q[0] + q[1] > 0}
            if quotas:
                part_assigns, wc_missed = _assign_split_members(
                    c, quotas, tables, guest_by_id, senior_age
                )
                assignments.extend(part_assigns)
                if wc_missed:
                    split_notes.append(f"split_wheelchair_not_accessible:{c.cid}")
                used_t = sorted(quotas)
                if len(used_t) > 1:
                    anchor = sol.split_anchors.get(c_idx)
                    if anchor is None or anchor not in used_t:
                        anchor = used_t[0]
                    near = {anchor} | nbrs_idx[anchor]
                    if any(t_idx not in near for t_idx in used_t):
                        split_notes.append(f"split_not_adjacent:{c.cid}")
            else:
                oversized_unseated.append(c.cid)
                reason = f"cluster_larger_than_table:{c.cid}"
                for mid in c.member_ids:
                    unseated.append(mid)
                    unseated_reasons[mid] = reason
            continue

        t_idx = fixed.fixed_cluster_table.get(c_idx, sol.whole_placement.get(c_idx))
        if t_idx is not None:
            tid = tables[t_idx].tid
            for mid in c.member_ids:
                is_low = guest_by_id.get(mid, {}).get("priority") == "low"
                assignments.append({"memberId": mid, "tableId": tid, "tentative": is_low})
        else:
            reason = (
                f"no_buffer_seat:{c.cid}"
                if c.normal_count == 0
                else f"unseated_cluster:{c.cid}"
            )
            for mid in c.member_ids:
                unseated.append(mid)
                unseated_reasons[mid] = reason

    _relocate_low_to_buffer(
        problem=problem,
        clusters=clusters,
        tables=tables,
        fixed=fixed,
        assignments=assignments,
        unseated=unseated,
        unseated_reasons=unseated_reasons,
        extra_notes=extra_notes,
    )
    if any(
        c.normal_count > 0 and all(m in unseated for m in c.member_ids)
        for c in clusters
    ):
        objective = _split_fallback(
            problem=problem,
            clusters=clusters,
            tables=tables,
            nbrs_idx=nbrs_idx,
            fixed=fixed,
            assignments=assignments,
            unseated=unseated,
            unseated_reasons=unseated_reasons,
            objective=objective,
            extra_notes=extra_notes,
        )

    # Final guard for pinned and split assignments: no strict-separation pair
    # may remain at the same or adjacent tables, even if the solver fell back.
    table_index = {table.tid: idx for idx, table in enumerate(tables)}
    assigned_by_guest = {str(a["memberId"]): a for a in assignments}
    removed_for_separation: list[str] = []
    for constraint in problem.get("constraints") or []:
        if constraint.get("type") not in {"keep_apart", "feud"}:
            continue
        ids = [str(mid) for mid in (constraint.get("memberIds") or [])]
        if len(ids) != 2:
            continue
        first, second = ids
        a = assigned_by_guest.get(first)
        b = assigned_by_guest.get(second)
        if a is None or b is None:
            continue
        ta = table_index.get(str(a["tableId"]))
        tb = table_index.get(str(b["tableId"]))
        if ta is not None and tb is not None and (ta == tb or tb in nbrs_idx[ta]):
            assignments.remove(b)
            assigned_by_guest.pop(second, None)
            if second not in unseated:
                unseated.append(second)
            unseated_reasons[second] = "strict_separation_same_or_adjacent_table"
            removed_for_separation.append(second)
    if removed_for_separation:
        extra_notes.append(f"strict_separation_unseated:{len(removed_for_separation)}")

    assignments.sort(key=lambda a: a["memberId"])
    unseated.sort()

    # Single shared clusterSplits computation across pins_span_tables and oversized splits.
    by_guest = {a["memberId"]: a["tableId"] for a in assignments}
    cluster_splits = sorted(
        c.cid
        for c in clusters
        if len({tidx_by_id[by_guest[m]] for m in c.member_ids if m in by_guest}) > 1
    )

    oversized_ids = oversized_cluster_ids(problem)
    if oversized_ids:
        extra_notes.append(f"oversized_clusters:{','.join(oversized_ids)}")

    tables_used = len({a["tableId"] for a in assignments})
    note_parts = [f"Seated {len(assignments)} guest(s) across {tables_used} table(s)."]
    if oversized_unseated:
        note_parts.append(f"cluster_larger_than_table: {', '.join(oversized_unseated)}.")
    if solver_name == "greedy_fallback":
        note_parts.append("Used greedy_fallback.")
    note_parts.extend(split_notes)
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
            "clusterSplits": cluster_splits,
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
    clusters, tables, nbrs_idx, guest_by_id, senior_age, keep_apart_pairs, feud_pairs, fixed = _prepare(problem)
    extra_notes: list[str] = []

    num_c = len(clusters)
    num_t = len(tables)
    whole_indices, split_indices = _partition_free_clusters(clusters, tables, fixed)
    whole_set = set(whole_indices)
    split_set = set(split_indices)

    if num_c == 0 or num_t == 0 or (not whole_indices and not split_indices):
        sol = _Solution(whole_placement={}, split_quotas={}, split_anchors={})
        obj = _score_solution(sol, clusters, tables, nbrs_idx, feud_pairs, fixed, whole_indices, split_indices)
        return _assemble_plan(
            problem=problem,
            clusters=clusters,
            tables=tables,
            nbrs_idx=nbrs_idx,
            guest_by_id=guest_by_id,
            senior_age=senior_age,
            sol=sol,
            fixed=fixed,
            objective=obj,
            status="optimal",
            solver_name="cpsat",
            elapsed_sec=time.perf_counter() - started,
            extra_notes=extra_notes,
        )

    # Greedy warm-start + fallback candidate (honours pins and oversized splits)
    greedy_sol = _greedy_place_prepared(
        clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices
    )
    greedy_obj = _score_solution(
        greedy_sol, clusters, tables, nbrs_idx, feud_pairs, fixed, whole_indices, split_indices
    )

    model = cp_model.CpModel()
    obj_terms: list[cp_model.LinearExpr] = []

    # Whole-cluster variables: x[c][t], u[c]
    x: dict[int, list[cp_model.IntVar | None]] = {}
    u: dict[int, cp_model.IntVar] = {}
    for c_idx in whole_indices:
        c = clusters[c_idx]
        row: list[cp_model.IntVar | None] = [None] * num_t
        u_var = model.new_bool_var(f"u_{c_idx}")
        u[c_idx] = u_var
        eligible_vars: list[cp_model.IntVar] = []
        for t_idx, t in enumerate(tables):
            avail_physical = t.seats - fixed.pinned_used_by_table[t_idx]
            if c.size <= avail_physical and c.normal_count <= t.normal_cap:
                xv = model.new_bool_var(f"x_{c_idx}_{t_idx}")
                row[t_idx] = xv
                eligible_vars.append(xv)
                if c.wheelchair and "accessible" not in t.tags:
                    obj_terms.append(_W_ACCESS_MISSING * xv)
                if c.elders and "warm" not in t.tags:
                    obj_terms.append(_W_SENIOR_COLD * xv)
                if c.kids and "kids" not in t.tags:
                    obj_terms.append(_W_KIDS_NO_TAG * xv)
        x[c_idx] = row
        model.add(sum(eligible_vars) + u_var == 1)
        if c.normal_count > 0:
            obj_terms.append(_W_UNSEATED_NORMAL * c.normal_count * u_var)
        if c.low_count > 0:
            obj_terms.append(_W_UNSEATED_LOW * c.low_count * u_var)

    # Oversized splittable cluster variables: nN[c][t], nL[c][t], z[c][t], anchor[c][t], f[c][t], seated[c]
    nN: dict[int, list[cp_model.IntVar]] = {}
    nL: dict[int, list[cp_model.IntVar]] = {}
    z: dict[int, list[cp_model.IntVar]] = {}
    anchor: dict[int, list[cp_model.IntVar]] = {}
    seated_split: dict[int, cp_model.IntVar] = {}
    for c_idx in split_indices:
        c = clusters[c_idx]
        s_var = model.new_bool_var(f"seated_{c_idx}")
        seated_split[c_idx] = s_var
        unseated_var = 1 - s_var
        if c.normal_count > 0:
            obj_terms.append(_W_UNSEATED_NORMAL * c.normal_count * unseated_var)
        if c.low_count > 0:
            obj_terms.append(_W_UNSEATED_LOW * c.low_count * unseated_var)

        nN_row: list[cp_model.IntVar] = []
        nL_row: list[cp_model.IntVar] = []
        z_row: list[cp_model.IntVar] = []
        a_row: list[cp_model.IntVar] = []
        for t_idx, t in enumerate(tables):
            avail_physical = max(0, t.seats - fixed.pinned_used_by_table[t_idx])
            max_n = min(c.normal_count, t.normal_cap, avail_physical)
            max_l = min(c.low_count, avail_physical)
            nn_v = model.new_int_var(0, max_n, f"nN_{c_idx}_{t_idx}")
            nl_v = model.new_int_var(0, max_l, f"nL_{c_idx}_{t_idx}")
            z_v = model.new_bool_var(f"z_{c_idx}_{t_idx}")
            a_v = model.new_bool_var(f"a_{c_idx}_{t_idx}")
            model.add(nn_v + nl_v >= z_v)
            model.add(nn_v + nl_v <= min(c.size, avail_physical) * z_v)
            model.add(a_v <= z_v)
            nN_row.append(nn_v)
            nL_row.append(nl_v)
            z_row.append(z_v)
            a_row.append(a_v)

        nN[c_idx] = nN_row
        nL[c_idx] = nL_row
        z[c_idx] = z_row
        anchor[c_idx] = a_row

        model.add(sum(nN_row) == c.normal_count * s_var)
        model.add(sum(nL_row) == c.low_count * s_var)
        model.add(sum(a_row) == s_var)

        # Fewest parts penalty: per used table beyond the first.
        obj_terms.append(_W_SPLIT_PART * (sum(z_row) - s_var))

        # Star-adjacency soft fallback: f[c][t] = 1 if z[c][t] and anchor not in {t} | nbrs[t].
        for t_idx in range(num_t):
            near = {t_idx} | nbrs_idx[t_idx]
            f_v = model.new_bool_var(f"far_{c_idx}_{t_idx}")
            model.add(f_v >= z_row[t_idx] - sum(a_row[nt] for nt in near))
            obj_terms.append(_W_SPLIT_FAR * f_v)

    # Table capacity (total incl. pins + non-pinned normal buffer limit), table-used, one-empty-seat
    for t_idx, t in enumerate(tables):
        pinned_occ = fixed.pinned_used_by_table[t_idx]
        occ_terms: list[cp_model.LinearExpr] = []
        norm_terms: list[cp_model.LinearExpr] = []
        t_bools: list[cp_model.IntVar] = []
        for c_idx in whole_indices:
            xv = x[c_idx][t_idx]
            if xv is not None:
                occ_terms.append(clusters[c_idx].size * xv)
                norm_terms.append(clusters[c_idx].normal_count * xv)
                t_bools.append(xv)
        for c_idx in split_indices:
            occ_terms.append(nN[c_idx][t_idx] + nL[c_idx][t_idx])
            norm_terms.append(nN[c_idx][t_idx])
            t_bools.append(z[c_idx][t_idx])

        if not t_bools:
            continue
        free_occ_expr = sum(occ_terms)
        norm_expr = sum(norm_terms)
        model.add(pinned_occ + free_occ_expr <= t.seats)
        model.add(norm_expr <= t.normal_cap)

        used = model.new_bool_var(f"used_{t_idx}")
        if pinned_occ > 0:
            model.add(used == 1)
        else:
            model.add(sum(t_bools) >= used)
            model.add(sum(t_bools) <= len(t_bools) * used)
        obj_terms.append(_W_TABLE_USED * used)

        one_empty = model.new_bool_var(f"one_empty_{t_idx}")
        model.add(t.seats - (pinned_occ + free_occ_expr) == 1).only_enforce_if(one_empty)
        model.add(t.seats - (pinned_occ + free_occ_expr) != 1).only_enforce_if(one_empty.Not())
        obj_terms.append(_W_ONE_EMPTY_SEAT * one_empty)

    def _occ_var(c_idx: int, t_idx: int) -> cp_model.IntVar | None:
        if c_idx in whole_set:
            return x[c_idx][t_idx]
        if c_idx in split_set:
            return z[c_idx][t_idx]
        return None

    # Strict separation across same or adjacent tables, including split clusters and pins.
    for ca, cb in keep_apart_pairs:
        ca_pin = fixed.fixed_cluster_table.get(ca)
        cb_pin = fixed.fixed_cluster_table.get(cb)
        if (ca in whole_set or ca in split_set) and (cb in whole_set or cb in split_set):
            for ta in range(num_t):
                va = _occ_var(ca, ta)
                if va is None:
                    continue
                for tb in {ta, *nbrs_idx[ta]}:
                    vb = _occ_var(cb, tb)
                    if vb is not None:
                        model.add(va + vb <= 1)
        elif (ca in whole_set or ca in split_set) and cb_pin is not None:
            for ta in {cb_pin, *nbrs_idx[cb_pin]}:
                va = _occ_var(ca, ta)
                if va is not None:
                    model.add(va == 0)
        elif (cb in whole_set or cb in split_set) and ca_pin is not None:
            for tb in {ca_pin, *nbrs_idx[ca_pin]}:
                vb = _occ_var(cb, tb)
                if vb is not None:
                    model.add(vb == 0)

    # feud across different clusters (soft), including split and pinned clusters
    for p_idx, (ca, cb) in enumerate(feud_pairs):
        ca_pin = fixed.fixed_cluster_table.get(ca)
        cb_pin = fixed.fixed_cluster_table.get(cb)
        if (ca in whole_set or ca in split_set) and (cb in whole_set or cb in split_set):
            for t_idx in range(num_t):
                va, vb = _occ_var(ca, t_idx), _occ_var(cb, t_idx)
                if va is not None and vb is not None:
                    same = model.new_bool_var(f"feud_{p_idx}_{t_idx}")
                    model.add(same >= va + vb - 1)
                    obj_terms.append(_W_FEUD_SAME_TABLE * same)
        elif (ca in whole_set or ca in split_set) and cb_pin is not None:
            va = _occ_var(ca, cb_pin)
            if va is not None:
                obj_terms.append(_W_FEUD_SAME_TABLE * va)
        elif (cb in whole_set or cb in split_set) and ca_pin is not None:
            vb = _occ_var(cb, ca_pin)
            if vb is not None:
                obj_terms.append(_W_FEUD_SAME_TABLE * vb)

    # Warm-start hints from greedy solution
    for c_idx in whole_indices:
        chosen_t = greedy_sol.whole_placement.get(c_idx)
        model.add_hint(u[c_idx], int(chosen_t is None))
        for t_idx in range(num_t):
            xv = x[c_idx][t_idx]
            if xv is not None:
                model.add_hint(xv, int(t_idx == chosen_t))

    for c_idx in split_indices:
        quotas = greedy_sol.split_quotas.get(c_idx) or {}
        g_anchor = greedy_sol.split_anchors.get(c_idx)
        is_seated = bool(quotas)
        model.add_hint(seated_split[c_idx], int(is_seated))
        for t_idx in range(num_t):
            nn, nl = quotas.get(t_idx, (0, 0))
            model.add_hint(nN[c_idx][t_idx], nn)
            model.add_hint(nL[c_idx][t_idx], nl)
            model.add_hint(z[c_idx][t_idx], int(nn + nl > 0))
            model.add_hint(anchor[c_idx][t_idx], int(is_seated and t_idx == g_anchor))

    model.minimize(sum(obj_terms))

    elapsed_build = time.perf_counter() - started
    wall_budget = max(0.05, limit - elapsed_build)
    solver = cp_model.CpSolver()
    # Deterministic time is the PRIMARY stopping rule (independent of CPU speed);
    # max_time_in_seconds is a SAFETY wall cap so Lambda never times out.
    solver.parameters.max_deterministic_time = _DEFAULT_MAX_DET_TIME
    solver.parameters.relative_gap_limit = _DEFAULT_RELATIVE_GAP_LIMIT
    solver.parameters.max_time_in_seconds = wall_budget
    solver.parameters.random_seed = int(seed)
    solver.parameters.num_search_workers = num_workers
    solve_started = time.perf_counter()
    solve_status = solver.solve(model)
    elapsed_solve = time.perf_counter() - solve_started
    hit_wall_cap = elapsed_solve >= wall_budget * 0.95

    if solve_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if solve_status == cp_model.FEASIBLE and hit_wall_cap:
            extra_notes.append("stopped_by_time_cap")
        wp: dict[int, int | None] = {
            c_idx: next(
                (t_idx for t_idx in range(num_t) if x[c_idx][t_idx] is not None and solver.value(x[c_idx][t_idx])),
                None,
            )
            for c_idx in whole_indices
        }
        sq: dict[int, dict[int, tuple[int, int]]] = {}
        sa: dict[int, int | None] = {}
        for c_idx in split_indices:
            if solver.value(seated_split[c_idx]):
                q = {}
                for t_idx in range(num_t):
                    nn = int(solver.value(nN[c_idx][t_idx]))
                    nl = int(solver.value(nL[c_idx][t_idx]))
                    if nn + nl > 0:
                        q[t_idx] = (nn, nl)
                sq[c_idx] = q
                sa[c_idx] = next(
                    (t_idx for t_idx in range(num_t) if solver.value(anchor[c_idx][t_idx])),
                    None,
                )
            else:
                sq[c_idx] = {}
                sa[c_idx] = None
        cpsat_sol = _Solution(whole_placement=wp, split_quotas=sq, split_anchors=sa)
        cpsat_obj = _score_solution(
            cpsat_sol, clusters, tables, nbrs_idx, feud_pairs, fixed, whole_indices, split_indices
        )
        if cpsat_obj <= greedy_obj:
            final_sol = cpsat_sol
            final_obj = cpsat_obj
            solver_name = "cpsat"
            status_str = "optimal" if solve_status == cp_model.OPTIMAL else "feasible"
        else:
            final_sol = greedy_sol
            final_obj = greedy_obj
            solver_name = "greedy_fallback"
            status_str = "feasible"
            extra_notes.append("Greedy plan scored better than CP-SAT plan.")
    else:
        final_sol = greedy_sol
        final_obj = greedy_obj
        solver_name = "greedy_fallback"
        status_str = "timeout" if solve_status == cp_model.UNKNOWN else "feasible"
        if solve_status == cp_model.UNKNOWN and hit_wall_cap:
            extra_notes.append("stopped_by_time_cap")
        extra_notes.append(f"CP-SAT returned {solver.status_name(solve_status)}; fell back to greedy.")

    return _assemble_plan(
        problem=problem,
        clusters=clusters,
        tables=tables,
        nbrs_idx=nbrs_idx,
        guest_by_id=guest_by_id,
        senior_age=senior_age,
        sol=final_sol,
        fixed=fixed,
        objective=final_obj,
        status=status_str,
        solver_name=solver_name,
        elapsed_sec=time.perf_counter() - started,
        extra_notes=extra_notes,
    )
