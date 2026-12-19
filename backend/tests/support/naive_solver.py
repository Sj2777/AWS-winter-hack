"""Simple first-fit-decreasing cluster solver for RS-1 self-testing.

Not optimized — exists only to exercise ``plan_checker`` and ``solve_fixture``
until RS-2 replaces ``backend/app/plans/generator.py``.
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

from .plan_checker import buffer_share, table_neighbors


def _can_place(
    gid: str,
    tid: str,
    *,
    guest_by_id: dict[str, dict[str, Any]],
    table_by_id: dict[str, dict[str, Any]],
    buf_shares: dict[str, int],
    table_total: dict[str, int],
    table_normal: dict[str, int],
    table_guests: dict[str, set[str]],
    keep_apart_adj: dict[str, set[str]],
) -> bool:
    seats = int(table_by_id[tid]["seats"])
    if table_total[tid] + 1 > seats:
        return False
    is_normal = guest_by_id[gid].get("priority", "normal") == "normal"
    if is_normal and table_normal[tid] + 1 > seats - buf_shares[tid]:
        return False
    if keep_apart_adj.get(gid, set()) & table_guests[tid]:
        return False
    return True


def _place(
    gid: str,
    tid: str,
    *,
    guest_by_id: dict[str, dict[str, Any]],
    assigned: dict[str, str],
    table_total: dict[str, int],
    table_normal: dict[str, int],
    table_guests: dict[str, set[str]],
) -> None:
    assigned[gid] = tid
    table_total[tid] += 1
    if guest_by_id[gid].get("priority", "normal") == "normal":
        table_normal[tid] += 1
    table_guests[tid].add(gid)


def solve_naive(problem: dict[str, Any], *, seed: int = 1) -> dict[str, Any]:
    """Place clusters greedily respecting capacity, buffer, keep_apart, and pins."""
    del seed  # deterministic without randomness
    t0 = time.perf_counter()

    tables: list[dict[str, Any]] = problem.get("tables") or []
    guests: list[dict[str, Any]] = problem.get("guests") or []
    clusters: list[dict[str, Any]] = problem.get("clusters") or []
    constraints: list[dict[str, Any]] = problem.get("constraints") or []
    pinned_assignments: list[dict[str, Any]] = problem.get("pinnedAssignments") or []
    settings: dict[str, Any] = problem.get("settings") or {}

    table_by_id = {str(t["id"]): t for t in tables}
    guest_by_id = {str(g["id"]): g for g in guests}
    table_ids = [str(t["id"]) for t in tables]
    buf_shares = buffer_share(tables, int(settings.get("bufferSeats", 0)))
    nbrs = table_neighbors(tables)
    max_normal_cap = max(
        (int(t["seats"]) - buf_shares[str(t["id"])] for t in tables),
        default=0,
    )

    keep_apart_adj: dict[str, set[str]] = defaultdict(set)
    for con in constraints:
        if con.get("type") == "keep_apart":
            mids = [str(m) for m in (con.get("memberIds") or [])]
            if len(mids) == 2:
                a, b = mids
                keep_apart_adj[a].add(b)
                keep_apart_adj[b].add(a)

    assigned: dict[str, str] = {}
    unseated_reasons: dict[str, str] = {}
    table_total: dict[str, int] = {tid: 0 for tid in table_ids}
    table_normal: dict[str, int] = {tid: 0 for tid in table_ids}
    table_guests: dict[str, set[str]] = {tid: set() for tid in table_ids}
    cluster_splits: list[str] = []
    notes_parts: list[str] = []

    guest_pins: dict[str, str] = {
        str(p["guestId"]): str(p["tableId"]) for p in pinned_assignments
    }

    # 1. Detect intra-cluster keep_apart conflicts up front (do not crash).
    conflict_members: set[str] = set()
    for c in clusters:
        cid = str(c["id"])
        mids = [str(m) for m in (c.get("memberIds") or [])]
        mid_set = set(mids)
        for a in mids:
            clash = sorted(keep_apart_adj.get(a, set()) & mid_set)
            if clash and a not in conflict_members:
                # Mark the lexicographically later guest(s) conflicted to keep at least one.
                for b in clash:
                    if b > a:
                        conflict_members.add(b)
                        unseated_reasons[b] = (
                            f"keep_apart conflict within cluster {cid} with {a}"
                        )
                        notes_parts.append(
                            f"Conflict: {a} and {b} are in cluster {cid} with keep_apart."
                        )

    # 2. Honor hard guest pinnedAssignments first.
    for gid, tid in guest_pins.items():
        if gid in conflict_members:
            continue
        if tid in table_by_id and _can_place(
            gid, tid,
            guest_by_id=guest_by_id,
            table_by_id=table_by_id,
            buf_shares=buf_shares,
            table_total=table_total,
            table_normal=table_normal,
            table_guests=table_guests,
            keep_apart_adj=keep_apart_adj,
        ):
            _place(
                gid, tid,
                guest_by_id=guest_by_id,
                assigned=assigned,
                table_total=table_total,
                table_normal=table_normal,
                table_guests=table_guests,
            )

    # 3. Order remaining clusters:
    #    - cluster pinnedTableId first
    #    - normal priority before low priority
    #    - wheelchair need first
    #    - largest cluster first (FFD)
    def _sort_key(c: dict[str, Any]) -> tuple[int, int, int, int, str]:
        mids = [str(m) for m in (c.get("memberIds") or [])]
        has_pin = 0 if c.get("pinnedTableId") is not None else 1
        all_low = 1 if all(guest_by_id[m].get("priority") == "low" for m in mids) else 0
        wc = 0 if (c.get("needs") or {}).get("wheelchair") else 1
        return (has_pin, all_low, wc, -len(mids), str(c["id"]))

    def _preferred_tables(c: dict[str, Any]) -> list[str]:
        needs = c.get("needs") or {}
        def tkey(tid: str) -> tuple[int, int, int]:
            tags = set(table_by_id[tid].get("tags") or [])
            wc_miss = 1 if needs.get("wheelchair") and "accessible" not in tags else 0
            warm_miss = 1 if needs.get("elders") and "warm" not in tags else 0
            rem = int(table_by_id[tid]["seats"]) - table_total[tid]
            return (wc_miss, warm_miss, -rem)
        return sorted(table_ids, key=tkey)

    def _cluster_fits_table(mids: list[str], tid: str) -> bool:
        seats = int(table_by_id[tid]["seats"])
        extra_total = len(mids)
        extra_normal = sum(1 for m in mids if guest_by_id[m].get("priority", "normal") == "normal")
        if table_total[tid] + extra_total > seats:
            return False
        if table_normal[tid] + extra_normal > seats - buf_shares[tid]:
            return False
        for m in mids:
            if keep_apart_adj.get(m, set()) & table_guests[tid]:
                return False
        # Intra-cluster keep_apart check
        mid_set = set(mids)
        for m in mids:
            if keep_apart_adj.get(m, set()) & mid_set:
                return False
        return True

    for c in sorted(clusters, key=_sort_key):
        cid = str(c["id"])
        pending = [
            str(m) for m in (c.get("memberIds") or [])
            if str(m) not in assigned and str(m) not in conflict_members
        ]
        if not pending:
            continue

        pinned_tid = c.get("pinnedTableId")
        if pinned_tid is not None:
            tid = str(pinned_tid)
            if tid in table_by_id and _cluster_fits_table(pending, tid):
                for m in pending:
                    _place(
                        m, tid,
                        guest_by_id=guest_by_id,
                        assigned=assigned,
                        table_total=table_total,
                        table_normal=table_normal,
                        table_guests=table_guests,
                    )
            else:
                reason = f"pinned cluster {cid} cannot fit at table {tid}"
                for m in pending:
                    unseated_reasons[m] = reason
                notes_parts.append(reason)
            continue

        # Try placing whole cluster at a single table.
        placed = False
        for tid in _preferred_tables(c):
            if _cluster_fits_table(pending, tid):
                for m in pending:
                    _place(
                        m, tid,
                        guest_by_id=guest_by_id,
                        assigned=assigned,
                        table_total=table_total,
                        table_normal=table_normal,
                        table_guests=table_guests,
                    )
                placed = True
                break
        if placed:
            continue

        # Oversized cluster: split greedily across a connected pair/group of neighbouring tables.
        if len(pending) > max_normal_cap:
            split_done = False
            for start_tid in _preferred_tables(c):
                # BFS order starting from start_tid over neighbours only.
                component: list[str] = []
                seen = {start_tid}
                queue = [start_tid]
                while queue:
                    cur = queue.pop(0)
                    component.append(cur)
                    for nxt in sorted(nbrs.get(cur, ())):
                        if nxt not in seen:
                            seen.add(nxt)
                            queue.append(nxt)

                # Simulate placement into component in order.
                temp_assigned: dict[str, str] = {}
                temp_total = dict(table_total)
                temp_normal = dict(table_normal)
                temp_guests = {k: set(v) for k, v in table_guests.items()}
                ok_all = True
                for m in pending:
                    found = False
                    for tid in component:
                        if _can_place(
                            m, tid,
                            guest_by_id=guest_by_id,
                            table_by_id=table_by_id,
                            buf_shares=buf_shares,
                            table_total=temp_total,
                            table_normal=temp_normal,
                            table_guests=temp_guests,
                            keep_apart_adj=keep_apart_adj,
                        ):
                            _place(
                                m, tid,
                                guest_by_id=guest_by_id,
                                assigned=temp_assigned,
                                table_total=temp_total,
                                table_normal=temp_normal,
                                table_guests=temp_guests,
                            )
                            found = True
                            break
                    if not found:
                        ok_all = False
                        break
                if ok_all:
                    for m, tid in temp_assigned.items():
                        _place(
                            m, tid,
                            guest_by_id=guest_by_id,
                            assigned=assigned,
                            table_total=table_total,
                            table_normal=table_normal,
                            table_guests=table_guests,
                        )
                    used_tids = set(temp_assigned.values())
                    if len(used_tids) > 1:
                        cluster_splits.append(cid)
                        notes_parts.append(
                            f"Split oversized cluster {cid} across {sorted(used_tids)}."
                        )
                    split_done = True
                    break
            if split_done:
                continue

        # Could not place cluster; record unseated reasons.
        for m in pending:
            prio = guest_by_id[m].get("priority", "normal")
            unseated_reasons[m] = (
                "no buffer seat available" if prio == "low" else f"no table could fit cluster {cid}"
            )

    assignments = [
        {
            "memberId": str(g["id"]),
            "tableId": assigned[str(g["id"])],
            "tentative": guest_by_id[str(g["id"])].get("priority") == "low",
        }
        for g in guests
        if str(g["id"]) in assigned
    ]
    unseated = [str(g["id"]) for g in guests if str(g["id"]) not in assigned]
    for gid in unseated:
        unseated_reasons.setdefault(gid, "unseated by naive solver")

    solve_ms = max(0, int((time.perf_counter() - t0) * 1000))
    summary = f"Seated {len(assignments)} guest(s) across {len({a['tableId'] for a in assignments})} table(s)."
    if notes_parts:
        summary = f"{summary} {' '.join(notes_parts)}"

    return {
        "id": "p_naive01",
        "eventId": str(problem["eventId"]),
        "version": 1,
        "basedOnRevision": int(problem.get("revision", 0)),
        "stale": False,
        "assignments": assignments,
        "unseated": unseated,
        "unseatedReasons": unseated_reasons,
        "stats": {
            "status": "feasible",
            "objective": 0.0,
            "solveMs": solve_ms,
            "notes": summary,
            "clusterSplits": cluster_splits,
        },
    }
