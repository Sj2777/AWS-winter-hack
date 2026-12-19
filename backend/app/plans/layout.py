"""Shared table-neighbour geometry helper for the cluster seating solver.

Prefers an explicit ``neighbors`` list on each table if present; otherwise
derives neighbours using a scale-independent rule:
    1. Distance: ``d(a, b) = hypot((xa - xb) * 1.5, ya - yb)``
       (1.5 x-scaling reflects the 3:2 reference hall aspect ratio in
       ``generator.py``).
    2. For each table ``t``, ``nn(t)`` is its distance to its single nearest
       other table (ties broken by table id).
    3. ``m`` = median of positive ``nn(t)`` values (0 if none exist).
    4. ``thr = 1.5 * m + 1e-9`` (float tolerance).
    5. Symmetric edge ``a ~ b`` if ``d(a, b) <= thr``, OR ``b`` is ``a``'s
       nearest table, OR ``a`` is ``b``'s nearest table. Coincident tables
       (``d == 0``) are always neighbours.

Scale independent: 1.5 x median NN distance includes direct grid neighbours
and, depending on aspect, some diagonals; guarantees every table has at least
its nearest neighbour (when >= 2 tables exist).
"""

from __future__ import annotations

import math
import statistics
from typing import Any

_X_ASPECT_SCALE = 1.5
_NN_THRESHOLD_FACTOR = 1.5
_EPS = 1e-9


def table_neighbors(tables: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Return deterministic symmetric adjacency map ``{table_id: {neighbours}}``."""
    sorted_tables = sorted(tables, key=lambda t: str(t["id"]))
    ids = [str(t["id"]) for t in sorted_tables]
    id_set = set(ids)
    nbrs: dict[str, set[str]] = {tid: set() for tid in ids}

    if len(ids) < 2:
        return nbrs

    has_explicit = any("neighbors" in t and t["neighbors"] is not None for t in sorted_tables)
    if has_explicit:
        for t in sorted_tables:
            tid = str(t["id"])
            for other in t.get("neighbors") or []:
                oid = str(other)
                if oid in id_set and oid != tid:
                    nbrs[tid].add(oid)
                    nbrs[oid].add(tid)
        return nbrs

    pts = [
        (float(t["position"]["x"]), float(t["position"]["y"]))
        for t in sorted_tables
    ]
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
                d = math.hypot((pts[i][0] - pts[j][0]) * _X_ASPECT_SCALE, pts[i][1] - pts[j][1])
                dists[key] = d
            if d < best_d or (d == best_d and ids[j] < ids[best_j]):
                best_d = d
                best_j = j
        nearest_idx[i] = best_j
        nn_vals.append(best_d)

    pos_nn = [v for v in nn_vals if v > 0.0]
    m = statistics.median(pos_nn) if pos_nn else 0.0
    thr = _NN_THRESHOLD_FACTOR * m + _EPS

    for i in range(n):
        ni = nearest_idx[i]
        nbrs[ids[i]].add(ids[ni])
        nbrs[ids[ni]].add(ids[i])
        for j in range(i + 1, n):
            if dists[(i, j)] <= thr:
                nbrs[ids[i]].add(ids[j])
                nbrs[ids[j]].add(ids[i])

    return nbrs
