"""RS-4 tests: oversized-cluster splitting across neighbouring tables."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from ortools.sat.python import cp_model

from app.plans import cluster_solver
from app.plans import layout as app_layout
from tests.support.plan_checker import (
    assert_plan_ok,
    check_plan,
    table_neighbors as checker_table_neighbors,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
S1_DIR = REPO_ROOT / "backend" / "tests" / "fixtures" / "s1"
EDGE_DIR = Path(__file__).resolve().parent / "fixtures"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _guest(gid: str, *, age: int = 30, priority: str = "normal", wheelchair: bool = False) -> dict:
    return {
        "id": gid,
        "name": gid,
        "age": age,
        "priority": priority,
        "familySide": "bride" if priority == "normal" else None,
        "vipTier": 0,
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
) -> dict:
    return {
        "id": cid,
        "memberIds": member_ids,
        "needs": {"wheelchair": wheelchair, "elders": elders, "kids": kids},
        "pinnedTableId": pinned_table_id,
        "closed": False,
    }


def _table(tid: str, seats: int, x: float, y: float, tags: list[str] | None = None) -> dict:
    return {"id": tid, "label": tid.upper(), "seats": seats, "tags": tags or [], "position": {"x": x, "y": y}}


def test_neighbour_parity_with_checker() -> None:
    tables = [
        _table("t1", 10, 0.20, 0.50),
        _table("t2", 10, 0.28, 0.50),
        _table("t3", 10, 0.80, 0.50),
    ]
    assert app_layout.table_neighbors(tables) == checker_table_neighbors(tables)


def test_edge_oversized_cluster_splits_into_2_neighbouring_parts() -> None:
    prob = _load(EDGE_DIR / "edge-oversized-cluster.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["unseated"] == []
    assert plan["stats"]["clusterSplits"] == ["c_000000000001"]
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    c_big = next(c for c in prob["clusters"] if c["id"] == "c_000000000001")
    used = {by_guest[m] for m in c_big["memberIds"]}
    assert len(used) == 2


def test_250_fixture_splits_oversized_cluster_c1() -> None:
    prob = _load(S1_DIR / "problem-input-250.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert "c_000000000001" in plan["stats"]["clusterSplits"]
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    c1 = next(c for c in prob["clusters"] if c["id"] == "c_000000000001")
    assert all(m in by_guest for m in c1["memberIds"])


def test_cluster_larger_than_total_capacity_stays_unseated() -> None:
    prob = {
        "eventId": "e_huge",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [_table("t1", 4, 0.2, 0.5), _table("t2", 4, 0.28, 0.5)],
        "guests": [_guest(f"g_{i}") for i in range(1, 11)],
        "clusters": [_cluster("c_huge", [f"g_{i}" for i in range(1, 11)])],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert len(plan["unseated"]) == 10
    assert all("cluster_larger_than_table:c_huge" in r for r in plan["unseatedReasons"].values())


def test_non_adjacent_fallback_and_checker_note() -> None:
    # Two clusters of close tables (t1/t1b on left, t2/t2b on right) keep median NN small,
    # while t1b and t2b are full with pinned guests so c_far MUST split across far tables t1 & t2.
    prob = {
        "eventId": "e_far",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            _table("t1", 5, 0.10, 0.50),
            _table("t1b", 2, 0.15, 0.50),
            _table("t2", 5, 0.90, 0.50),
            _table("t2b", 2, 0.95, 0.50),
        ],
        "guests": [_guest(f"g_{i}") for i in range(1, 9)] + [_guest(f"p_{i}") for i in range(1, 5)],
        "clusters": [
            _cluster("c_far", [f"g_{i}" for i in range(1, 9)]),
            _cluster("c_p1", ["p_1", "p_2"], pinned_table_id="t1b"),
            _cluster("c_p2", ["p_3", "p_4"], pinned_table_id="t2b"),
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert plan["unseated"] == []
    assert "split_not_adjacent:c_far" in plan["stats"]["notes"]
    assert plan["stats"]["clusterSplits"] == ["c_far"]

    # Reported -> PASS with soft_note
    res_ok = check_plan(prob, plan)
    assert res_ok.ok is True
    assert any("split_not_adjacent" in n for n in res_ok.soft_notes)

    # Without the note -> FAIL with cluster_split violation
    silent = copy.deepcopy(plan)
    silent["stats"]["notes"] = "Seated 12 guest(s) across 4 table(s)."
    res_bad = check_plan(prob, silent)
    assert res_bad.ok is False
    assert any(v.code == "cluster_split" for v in res_bad.violations)


def test_fewest_parts_15_members_tables_of_10_uses_2_parts() -> None:
    prob = {
        "eventId": "e_fewest",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            _table("t1", 10, 0.20, 0.50),
            _table("t2", 10, 0.28, 0.50),
            _table("t3", 10, 0.36, 0.50),
        ],
        "guests": [_guest(f"g_{i}") for i in range(1, 16)],
        "clusters": [_cluster("c_15", [f"g_{i}" for i in range(1, 16)])],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    tables_used = {a["tableId"] for a in plan["assignments"]}
    assert len(tables_used) == 2


def test_mixed_priority_split_cluster_respects_buffer() -> None:
    # 2 tables of 6, bufferSeats=2 -> normal cap = 5 each (10 normal, 2 buffer).
    # Cluster of 10 normal + 2 low -> normals <= 5 per table, lows use buffer.
    prob = {
        "eventId": "e_mixed",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 2},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [_table("t1", 6, 0.20, 0.50), _table("t2", 6, 0.28, 0.50)],
        "guests": [_guest(f"g_n{i}", priority="normal") for i in range(1, 11)]
        + [_guest("g_l1", priority="low"), _guest("g_l2", priority="low")],
        "clusters": [
            _cluster(
                "c_mix",
                [f"g_n{i}" for i in range(1, 11)] + ["g_l1", "g_l2"],
            )
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["unseated"] == []


def test_wheelchair_member_in_split_cluster_gets_accessible_table() -> None:
    prob = {
        "eventId": "e_split_wc",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            _table("t1", 6, 0.20, 0.50, ["accessible"]),
            _table("t2", 6, 0.28, 0.50, []),
        ],
        "guests": [_guest("g_wc", wheelchair=True)] + [_guest(f"g_{i}") for i in range(1, 10)],
        "clusters": [_cluster("c_big_wc", ["g_wc"] + [f"g_{i}" for i in range(1, 10)], wheelchair=True)],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_wc"] == "t1"


def test_keep_apart_honoured_across_all_split_tables() -> None:
    prob = {
        "eventId": "e_ka_split",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            _table("t1", 5, 0.20, 0.50),
            _table("t2", 5, 0.28, 0.50),
            _table("t3", 5, 0.36, 0.50),
        ],
        "guests": [_guest(f"g_{i}") for i in range(1, 9)] + [_guest("g_other")],
        "clusters": [
            _cluster("c_split", [f"g_{i}" for i in range(1, 9)]),
            _cluster("s_other", ["g_other"]),
        ],
        "constraints": [{"id": "k1", "type": "keep_apart", "memberIds": ["g_1", "g_other"]}],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["unseated"] == []


def test_pin_round_trip_on_oversized_cluster() -> None:
    prob = _load(EDGE_DIR / "edge-oversized-cluster.json")
    first = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, first)
    assert first["stats"]["clusterSplits"] == ["c_000000000001"]

    prob2 = copy.deepcopy(prob)
    prob2["pinnedAssignments"] = [
        {"guestId": a["memberId"], "tableId": a["tableId"]}
        for a in first["assignments"]
    ]
    second = cluster_solver.solve_problem(prob2, seed=1, workers=1)
    assert_plan_ok(prob2, second)
    assert second["assignments"] == first["assignments"]
    assert second["stats"]["clusterSplits"] == ["c_000000000001"]
    assert "pin_exceeds_capacity" not in second["stats"]["notes"]


def test_greedy_fallback_and_determinism_on_oversized(monkeypatch) -> None:
    prob = _load(EDGE_DIR / "edge-oversized-cluster.json")
    p1 = cluster_solver.solve_problem(prob, seed=3, workers=1)
    p2 = cluster_solver.solve_problem(prob, seed=3, workers=1)
    assert p1["assignments"] == p2["assignments"]
    assert p1["stats"]["clusterSplits"] == p2["stats"]["clusterSplits"]

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    fb = cluster_solver.solve_problem(prob, seed=3, workers=1)
    assert_plan_ok(prob, fb)
    assert fb["stats"]["solver"] == "greedy_fallback"
    assert fb["stats"]["clusterSplits"] == ["c_000000000001"]
    assert fb["unseated"] == []
