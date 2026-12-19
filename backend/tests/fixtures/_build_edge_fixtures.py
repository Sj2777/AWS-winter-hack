"""Deterministic builder for RS-1 edge-case ProblemInput fixtures.

Run from repo root:
    backend\\.venv\\Scripts\\python.exe backend\\tests\\fixtures\\_build_edge_fixtures.py

Expected behaviour metadata is documented in comments here (NOT in the JSON
files, which must remain strict ``ProblemInput`` payloads per redesign_plan.md §7.2):

1. ``edge-oversized-cluster.json``:
   - Cluster ``c_big`` has 14 normal members; largest table holds 10 seats.
   - Tables ``t1``, ``t2``, ``t3`` sit on a close horizontal line (dx=0.08) so
     adjacent tables are neighbours under generator.py's ``hypot(1.5*dx, dy) <= 0.16``.
   - Expected: ``c_big`` is split across neighbouring tables and listed in
     ``stats.clusterSplits``.

2. ``edge-buffer-tight.json``:
   - 3 tables of 6 seats (18 total), ``bufferSeats=4`` -> 14 normal seats.
   - Exactly 14 normal guests + 6 low-priority guests (20 total > 18 seats).
   - Expected: all 14 normal guests seated within ``seats - buffer_share``;
     at most 4 low-priority guests seated in buffer seats; >= 2 low guests
     unseated with reasons.

3. ``edge-wheelchair-one-accessible.json``:
   - 3 tables of 6 seats; ONLY ``t1`` is tagged ``accessible``.
   - Wheelchair cluster ``c_wc`` (4 members) + singleton wheelchair guest ``g_5``.
   - Expected: both fit at ``t1`` (4 + 1 <= 6) when respecting buffer=0.

4. ``edge-pinned.json``:
   - ``pinnedAssignments`` pins ``g_1`` -> ``t1`` and ``g_2`` -> ``t2`` (hard).
   - Cluster ``c_fit`` (3 members) has ``pinnedTableId: "t2"`` (fits).
   - Cluster ``c_too_big`` (6 members) has ``pinnedTableId: "t3"`` (4 seats — cannot fit).
   - Expected: ``g_1``, ``g_2``, and ``c_fit`` sit at their pinned tables;
     ``c_too_big`` is unseated with a reason in ``unseatedReasons`` (no crash).

5. ``edge-keepapart-conflict.json``:
   - ``g_1`` and ``g_2`` are in the SAME cluster ``c_conflict`` AND have a
     ``keep_apart`` constraint ``k1``.
   - Expected: solver MUST NOT crash; conflict is reported in
     ``unseatedReasons`` and/or ``stats.notes``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OUT_DIR.parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from remap_fixture_ids import remap  # noqa: E402


def _guest(
    gid: str,
    name: str,
    age: int = 32,
    *,
    priority: str = "normal",
    side: str | None = "bride",
    vip: int = 0,
    wheelchair: bool = False,
) -> dict:
    return {
        "id": gid,
        "name": name,
        "age": age,
        "priority": priority,
        "familySide": side,
        "vipTier": vip,
        "wheelchair": wheelchair,
    }


def _cluster(
    cid: str,
    member_ids: list[str],
    *,
    wheelchair: bool = False,
    elders: bool = False,
    kids: bool = False,
    pinned_table_id: str | None = None,
    closed: bool = False,
) -> dict:
    return {
        "id": cid,
        "memberIds": member_ids,
        "needs": {"wheelchair": wheelchair, "elders": elders, "kids": kids},
        "pinnedTableId": pinned_table_id,
        "closed": closed,
    }


def _table(tid: str, label: str, seats: int, x: float, y: float, tags: list[str] | None = None) -> dict:
    return {
        "id": tid,
        "label": label,
        "seats": seats,
        "tags": tags or [],
        "position": {"x": x, "y": y},
    }


def _write(name: str, payload: dict) -> None:
    path = OUT_DIR / name
    payload = remap(payload, event_index=1)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path.name}")


def build_oversized_cluster() -> dict:
    tables = [
        _table("t1", "T1", 10, 0.20, 0.50, ["warm", "accessible"]),
        _table("t2", "T2", 10, 0.28, 0.50, ["warm"]),
        _table("t3", "T3", 10, 0.36, 0.50, []),
    ]
    guests = [_guest(f"g_{i}", f"BigFam {i}", age=65 if i == 1 else 30) for i in range(1, 15)]
    guests += [
        _guest("g_15", "Small A1", side="groom"),
        _guest("g_16", "Small A2", side="groom"),
        _guest("g_17", "Small B1", side="groom"),
        _guest("g_18", "Small B2", side="groom"),
    ]
    clusters = [
        _cluster("c_big", [f"g_{i}" for i in range(1, 15)], elders=True),
        _cluster("c_small_a", ["g_15", "g_16"]),
        _cluster("c_small_b", ["g_17", "g_18"]),
    ]
    return {
        "eventId": "e_edge_oversized",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": tables,
        "guests": guests,
        "clusters": clusters,
        "constraints": [],
        "pinnedAssignments": [],
    }


def build_buffer_tight() -> dict:
    tables = [
        _table("t1", "T1", 6, 0.20, 0.50, ["accessible", "warm"]),
        _table("t2", "T2", 6, 0.50, 0.50, []),
        _table("t3", "T3", 6, 0.80, 0.50, []),
    ]
    # 14 normal guests + 6 low-priority guests; bufferSeats=4 -> 14 normal seats.
    guests = [_guest(f"g_{i}", f"Normal {i}") for i in range(1, 15)]
    guests += [_guest(f"g_{i}", f"Walkin {i}", priority="low", side=None) for i in range(15, 21)]
    clusters = [
        _cluster("c_n1", ["g_1", "g_2", "g_3", "g_4"]),
        _cluster("c_n2", ["g_5", "g_6", "g_7", "g_8"]),
        _cluster("c_n3", ["g_9", "g_10", "g_11", "g_12"]),
        _cluster("s_g_13", ["g_13"]),
        _cluster("s_g_14", ["g_14"]),
    ] + [_cluster(f"s_g_{i}", [f"g_{i}"]) for i in range(15, 21)]
    return {
        "eventId": "e_edge_buffer",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 4},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": tables,
        "guests": guests,
        "clusters": clusters,
        "constraints": [],
        "pinnedAssignments": [],
    }


def build_wheelchair_one_accessible() -> dict:
    tables = [
        _table("t1", "T1", 6, 0.20, 0.50, ["accessible", "warm"]),
        _table("t2", "T2", 6, 0.50, 0.50, ["warm"]),
        _table("t3", "T3", 6, 0.80, 0.50, []),
    ]
    guests = [
        _guest("g_1", "Dadi Asha", age=78, wheelchair=True),
        _guest("g_2", "Rohan", age=44),
        _guest("g_3", "Kavita", age=42),
        _guest("g_4", "Diya", age=9),
        _guest("g_5", "Solo Wheelchair", age=66, wheelchair=True),
        _guest("g_6", "Friend A", side="groom"),
        _guest("g_7", "Friend B", side="groom"),
        _guest("g_8", "Friend C", side="groom"),
    ]
    clusters = [
        _cluster("c_wc", ["g_1", "g_2", "g_3", "g_4"], wheelchair=True, elders=True, kids=True),
        _cluster("s_g_5", ["g_5"], wheelchair=True, elders=True),
        _cluster("c_other", ["g_6", "g_7", "g_8"]),
    ]
    return {
        "eventId": "e_edge_wc",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": tables,
        "guests": guests,
        "clusters": clusters,
        "constraints": [],
        "pinnedAssignments": [],
    }


def build_pinned() -> dict:
    tables = [
        _table("t1", "T1", 6, 0.20, 0.50, ["accessible", "warm"]),
        _table("t2", "T2", 6, 0.50, 0.50, []),
        _table("t3", "T3", 4, 0.80, 0.50, []),
    ]
    guests = [
        _guest("g_1", "Pinned Guest 1"),
        _guest("g_2", "Pinned Guest 2"),
        _guest("g_3", "Fit A", side="groom"),
        _guest("g_4", "Fit B", side="groom"),
        _guest("g_5", "Fit C", side="groom"),
    ] + [_guest(f"g_{i}", f"TooBig {i}", side="groom") for i in range(6, 12)]
    clusters = [
        _cluster("s_g_1", ["g_1"]),
        _cluster("s_g_2", ["g_2"]),
        _cluster("c_fit", ["g_3", "g_4", "g_5"], pinned_table_id="t2"),
        _cluster("c_too_big", [f"g_{i}" for i in range(6, 12)], pinned_table_id="t3"),
    ]
    return {
        "eventId": "e_edge_pinned",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": tables,
        "guests": guests,
        "clusters": clusters,
        "constraints": [],
        "pinnedAssignments": [
            {"guestId": "g_1", "tableId": "t1"},
            {"guestId": "g_2", "tableId": "t2"},
        ],
    }


def build_keepapart_conflict() -> dict:
    tables = [
        _table("t1", "T1", 6, 0.20, 0.50, []),
        _table("t2", "T2", 6, 0.50, 0.50, []),
    ]
    guests = [
        _guest("g_1", "Conflict A"),
        _guest("g_2", "Conflict B"),
        _guest("g_3", "Conflict C"),
        _guest("g_4", "Other D", side="groom"),
    ]
    clusters = [
        _cluster("c_conflict", ["g_1", "g_2", "g_3"]),
        _cluster("s_g_4", ["g_4"]),
    ]
    return {
        "eventId": "e_edge_keepapart_conflict",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": tables,
        "guests": guests,
        "clusters": clusters,
        "constraints": [
            {"id": "k1", "type": "keep_apart", "memberIds": ["g_1", "g_2"]},
        ],
        "pinnedAssignments": [],
    }


def main() -> None:
    _write("edge-oversized-cluster.json", build_oversized_cluster())
    _write("edge-buffer-tight.json", build_buffer_tight())
    _write("edge-wheelchair-one-accessible.json", build_wheelchair_one_accessible())
    _write("edge-pinned.json", build_pinned())
    _write("edge-keepapart-conflict.json", build_keepapart_conflict())


if __name__ == "__main__":
    main()
