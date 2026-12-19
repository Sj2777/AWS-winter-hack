"""Reusable hard-rule plan checker for redesign ProblemInput / Plan payloads.

Accepts either raw dicts or Pydantic models (via ``model_dump(mode="json",
by_alias=True)``) matching ``redesign_plan.md`` §7.2 (ProblemInput) and §7.3
(Plan output, where assignments keep the field name ``memberId``).
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Violation:
    """A single hard-rule violation."""

    code: str
    message: str
    ids: tuple[str, ...] = ()

    def __str__(self) -> str:
        suffix = f" [{', '.join(self.ids)}]" if self.ids else ""
        return f"{self.code}: {self.message}{suffix}"


@dataclass
class CheckResult:
    """Outcome of ``check_plan``."""

    ok: bool
    violations: list[Violation] = field(default_factory=list)
    soft_notes: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        status = "PASS" if self.ok else f"FAIL ({len(self.violations)} violation(s))"
        lines = [status]
        for v in self.violations:
            lines.append(f"  - {v}")
        for note in self.soft_notes:
            lines.append(f"  (soft) {note}")
        return "\n".join(lines)


def _to_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json", by_alias=True)
    raise TypeError(f"Expected dict or Pydantic model, got {type(obj).__name__}")


def buffer_share(tables: list[dict[str, Any]], buffer_seats: int) -> dict[str, int]:
    """Spread ``buffer_seats`` evenly across tables.

    PROVISIONAL formula (RS-3 will confirm):
        base = buffer_seats // num_tables
        rem  = buffer_seats % num_tables
        first ``rem`` tables in problem order get ``base + 1``, the rest ``base``.
    """
    n = len(tables)
    if n == 0 or buffer_seats <= 0:
        return {str(t["id"]): 0 for t in tables}
    base, rem = divmod(buffer_seats, n)
    return {str(t["id"]): base + (1 if idx < rem else 0) for idx, t in enumerate(tables)}


def table_neighbors(tables: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Independent copy of the scale-independent neighbour rule (guarded by parity test).

    Scale independent: 1.5 x median NN distance includes direct grid neighbours
    and, depending on aspect, some diagonals; guarantees every table at least
    its nearest neighbour (when >= 2 tables exist).
    """
    sorted_tables = sorted(tables, key=lambda t: str(t["id"]))
    ids = [str(t["id"]) for t in sorted_tables]
    id_set = set(ids)
    nbrs: dict[str, set[str]] = {tid: set() for tid in ids}

    if len(ids) < 2:
        return nbrs

    if any("neighbors" in t and t["neighbors"] is not None for t in sorted_tables):
        for t in sorted_tables:
            tid = str(t["id"])
            for other in t.get("neighbors") or []:
                oid = str(other)
                if oid in id_set and oid != tid:
                    nbrs[tid].add(oid)
                    nbrs[oid].add(tid)
        return nbrs

    pts = [(float(t["position"]["x"]), float(t["position"]["y"])) for t in sorted_tables]
    n = len(ids)
    dists: dict[tuple[int, int], float] = {}
    nearest_idx: list[int] = [0] * n
    nn_vals: list[float] = []

    for i in range(n):
        best_j = -1
        best_d = math.inf
        for j in range(n):
            if i == j:
                continue
            key = (i, j) if i < j else (j, i)
            d = dists.get(key)
            if d is None:
                d = math.hypot((pts[i][0] - pts[j][0]) * 1.5, pts[i][1] - pts[j][1])
                dists[key] = d
            if d < best_d or (d == best_d and ids[j] < ids[best_j]):
                best_d = d
                best_j = j
        nearest_idx[i] = best_j
        nn_vals.append(best_d)

    pos_nn = [v for v in nn_vals if v > 0.0]
    m = statistics.median(pos_nn) if pos_nn else 0.0
    thr = 1.5 * m + 1e-9

    for i in range(n):
        ni = nearest_idx[i]
        nbrs[ids[i]].add(ids[ni])
        nbrs[ids[ni]].add(ids[i])
        for j in range(i + 1, n):
            if dists[(i, j)] <= thr:
                nbrs[ids[i]].add(ids[j])
                nbrs[ids[j]].add(ids[i])

    return nbrs


def _is_connected_subgraph(nodes: set[str], nbrs: dict[str, set[str]]) -> bool:
    if len(nodes) <= 1:
        return True
    start = next(iter(nodes))
    seen = {start}
    stack = [start]
    while stack:
        cur = stack.pop()
        for nxt in nbrs.get(cur, ()):
            if nxt in nodes and nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return seen == nodes


def check_plan(
    problem: dict[str, Any] | Any,
    plan: dict[str, Any] | Any,
    *,
    allow_split_clusters: bool = True,
) -> CheckResult:
    """Validate all hard rules on a plan for a redesign ProblemInput."""
    prob = _to_dict(problem)
    pln = _to_dict(plan)

    violations: list[Violation] = []
    soft_notes: list[str] = []

    tables: list[dict[str, Any]] = prob.get("tables") or []
    guests: list[dict[str, Any]] = prob.get("guests") or []
    clusters: list[dict[str, Any]] = prob.get("clusters") or []
    constraints: list[dict[str, Any]] = prob.get("constraints") or []
    pinned_assignments: list[dict[str, Any]] = prob.get("pinnedAssignments") or []
    settings: dict[str, Any] = prob.get("settings") or {}

    table_by_id = {str(t["id"]): t for t in tables}
    guest_by_id = {str(g["id"]): g for g in guests}
    seatable_ids: set[str] = set()
    guest_to_cluster: dict[str, str] = {}
    pinned_guest_ids: set[str] = {str(p["guestId"]) for p in pinned_assignments}
    for c in clusters:
        cid = str(c["id"])
        for mid in c.get("memberIds") or []:
            mid_s = str(mid)
            seatable_ids.add(mid_s)
            guest_to_cluster[mid_s] = cid
            if c.get("pinnedTableId") is not None:
                pinned_guest_ids.add(mid_s)

    buf_shares = buffer_share(tables, int(settings.get("bufferSeats", 0)))
    nbrs = table_neighbors(tables)

    assignments: list[dict[str, Any]] = pln.get("assignments") or []
    unseated_list: list[str] = [str(gid) for gid in (pln.get("unseated") or [])]
    unseated_set = set(unseated_list)
    unseated_reasons: dict[str, str] = {
        str(k): str(v) for k, v in (pln.get("unseatedReasons") or {}).items()
    }
    stats = pln.get("stats") or {}
    declared_splits: set[str] = {str(cid) for cid in (stats.get("clusterSplits") or [])}

    # --- Assignment ID & duplicate checks -----------------------------------
    assigned: dict[str, str] = {}
    table_total: Counter[str] = Counter()
    table_normal: Counter[str] = Counter()

    for a in assignments:
        gid = str(a["memberId"])
        tid = str(a["tableId"])
        if gid not in guest_by_id:
            violations.append(
                Violation("unknown_guest", f"Assignment references unknown guest {gid}.", (gid,))
            )
            continue
        if tid not in table_by_id:
            violations.append(
                Violation("unknown_table", f"Assignment for {gid} references unknown table {tid}.", (gid, tid))
            )
            continue
        if gid in assigned:
            violations.append(
                Violation("duplicate_assignment", f"Guest {gid} is assigned more than once.", (gid,))
            )
            continue
        assigned[gid] = tid
        table_total[tid] += 1
        # Buffer policy excludes pinned guests (they still count toward physical capacity).
        if guest_by_id[gid].get("priority", "normal") == "normal" and gid not in pinned_guest_ids:
            table_normal[tid] += 1

    # --- Missing / overlapping guests ---------------------------------------
    both = sorted(set(assigned) & unseated_set)
    for gid in both:
        violations.append(
            Violation("missing_guest", f"Guest {gid} is both assigned and unseated.", (gid,))
        )

    for gid in sorted(seatable_ids):
        if gid not in assigned and gid not in unseated_set:
            violations.append(
                Violation("missing_guest", f"Seatable guest {gid} is neither assigned nor unseated.", (gid,))
            )

    # --- Unseated reasons ---------------------------------------------------
    for gid in sorted(unseated_set):
        reason = unseated_reasons.get(gid, "").strip()
        if not reason:
            violations.append(
                Violation("unseated_without_reason", f"Unseated guest {gid} has no reason.", (gid,))
            )

    # --- Capacity & buffer --------------------------------------------------
    for tid, table in table_by_id.items():
        seats = int(table.get("seats", 0))
        if table_total[tid] > seats:
            violations.append(
                Violation(
                    "capacity",
                    f"Table {tid} has {table_total[tid]} guests (seats={seats}).",
                    (tid,),
                )
            )
        normal_cap = seats - buf_shares.get(tid, 0)
        if table_normal[tid] > normal_cap:
            violations.append(
                Violation(
                    "buffer",
                    f"Table {tid} has {table_normal[tid]} normal guests (normal cap={normal_cap}).",
                    (tid,),
                )
            )

    # --- keep_apart (hard) --------------------------------------------------
    notes_text = str(stats.get("notes") or "")
    for con in constraints:
        ctype = str(con.get("type") or "")
        mids = [str(m) for m in (con.get("memberIds") or [])]
        if len(mids) != 2:
            continue
        a, b = mids
        if ctype == "keep_apart":
            if a in assigned and b in assigned and assigned[a] == assigned[b]:
                same_cluster = (
                    a in guest_to_cluster
                    and b in guest_to_cluster
                    and guest_to_cluster[a] == guest_to_cluster[b]
                )
                if same_cluster and "keep_apart_inside_cluster" in notes_text:
                    soft_notes.append(
                        f"keep_apart_inside_cluster {con.get('id', '')}: {a} and {b} share cluster {guest_to_cluster[a]} (reported)"
                    )
                else:
                    violations.append(
                        Violation(
                            "keep_apart",
                            f"Constraint {con.get('id', '')} violated: {a} and {b} at {assigned[a]}.",
                            (a, b, assigned[a]),
                        )
                    )
        elif ctype == "feud":
            if a in assigned and b in assigned and assigned[a] == assigned[b]:
                soft_notes.append(f"feud {con.get('id', '')}: {a} and {b} share {assigned[a]}")

    # --- Hard pins (pinnedAssignments & cluster pinnedTableId) --------------
    for pin in pinned_assignments:
        gid = str(pin["guestId"])
        tid = str(pin["tableId"])
        if assigned.get(gid) != tid:
            actual = assigned.get(gid, "unseated")
            violations.append(
                Violation(
                    "pins",
                    f"Pinned guest {gid} expected at {tid}, got {actual}.",
                    (gid, tid),
                )
            )

    actually_split: set[str] = set()
    for c in clusters:
        cid = str(c["id"])
        mids = [str(m) for m in (c.get("memberIds") or [])]
        pinned_tid = c.get("pinnedTableId")

        tables_used = {assigned[m] for m in mids if m in assigned}
        if pinned_tid is not None:
            pinned_tid_s = str(pinned_tid)
            unseated_members = [m for m in mids if m in unseated_set]
            # Allowed: all members at pinned_tid, OR all members unseated with reasons.
            all_at_pin = len(unseated_members) == 0 and tables_used == {pinned_tid_s}
            all_unseated_with_reason = (
                len(tables_used) == 0
                and len(unseated_members) == len(mids)
                and all(unseated_reasons.get(m, "").strip() for m in mids)
            )
            if not (all_at_pin or all_unseated_with_reason):
                violations.append(
                    Violation(
                        "pins",
                        f"Cluster {cid} pinned to {pinned_tid_s}, but tables_used={sorted(tables_used)} and unseated={unseated_members}.",
                        (cid, pinned_tid_s),
                    )
                )

        # --- Cluster splits -------------------------------------------------
        if len(tables_used) > 1:
            actually_split.add(cid)
            if not allow_split_clusters:
                violations.append(
                    Violation(
                        "cluster_split",
                        f"Cluster {cid} is split across {sorted(tables_used)} (splits disallowed).",
                        (cid, *sorted(tables_used)),
                    )
                )
            elif cid not in declared_splits:
                violations.append(
                    Violation(
                        "cluster_split",
                        f"Cluster {cid} is split across {sorted(tables_used)} but missing from stats.clusterSplits.",
                        (cid, *sorted(tables_used)),
                    )
                )
            elif not _is_connected_subgraph(tables_used, nbrs):
                if f"split_not_adjacent:{cid}" in notes_text or (
                    "split_not_adjacent" in notes_text and cid in notes_text
                ):
                    soft_notes.append(
                        f"split_not_adjacent {cid}: parts at {sorted(tables_used)} (reported)"
                    )
                else:
                    violations.append(
                        Violation(
                            "cluster_split",
                            f"Cluster {cid} split across non-neighbouring tables {sorted(tables_used)}.",
                            (cid, *sorted(tables_used)),
                        )
                    )

        # Informational soft note: wheelchair cluster not on accessible table
        needs = c.get("needs") or {}
        if needs.get("wheelchair") and tables_used:
            for tid in sorted(tables_used):
                tags = table_by_id.get(tid, {}).get("tags") or []
                if "accessible" not in tags:
                    soft_notes.append(f"wheelchair cluster {cid} placed at non-accessible table {tid}")

    # Stale entries in stats.clusterSplits (declared but not actually split)
    for cid in sorted(declared_splits - actually_split):
        violations.append(
            Violation(
                "cluster_split",
                f"stats.clusterSplits lists {cid}, which is not split across tables.",
                (cid,),
            )
        )

    return CheckResult(ok=len(violations) == 0, violations=violations, soft_notes=soft_notes)


def assert_plan_ok(
    problem: dict[str, Any] | Any,
    plan: dict[str, Any] | Any,
    *,
    allow_split_clusters: bool = True,
) -> CheckResult:
    """Assert ``check_plan(...).ok`` and raise AssertionError with details if not."""
    result = check_plan(problem, plan, allow_split_clusters=allow_split_clusters)
    if not result.ok:
        raise AssertionError(str(result))
    return result
