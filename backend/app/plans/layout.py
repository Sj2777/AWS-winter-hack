"""Shared table-neighbour geometry helper for the cluster seating solver.

Prefers an explicit ``neighbors`` list on each table if present; otherwise
derives neighbours from ``position: {x, y}`` using the same threshold as
``backend/app/plans/generator.py:_compute_table_layout``:
    hypot((x1 - x2) * 1.5, y1 - y2) <= 0.16
"""

from __future__ import annotations

import math
from typing import Any


def table_neighbors(tables: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Return symmetric adjacency map ``{table_id: {neighbour_table_ids}}``."""
    ids = [str(t["id"]) for t in tables]
    id_set = set(ids)
    nbrs: dict[str, set[str]] = {tid: set() for tid in ids}

    has_explicit = any("neighbors" in t and t["neighbors"] is not None for t in tables)
    if has_explicit:
        for t in tables:
            tid = str(t["id"])
            for other in t.get("neighbors") or []:
                oid = str(other)
                if oid in id_set and oid != tid:
                    nbrs[tid].add(oid)
                    nbrs[oid].add(tid)
        return nbrs

    pts = [
        (float(t["position"]["x"]), float(t["position"]["y"]))
        for t in tables
    ]
    for i in range(len(tables)):
        for j in range(i + 1, len(tables)):
            dx = (pts[i][0] - pts[j][0]) * 1.5
            dy = pts[i][1] - pts[j][1]
            if math.hypot(dx, dy) <= 0.16:
                nbrs[ids[i]].add(ids[j])
                nbrs[ids[j]].add(ids[i])
    return nbrs
