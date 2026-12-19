"""Tests for the RS-2 cluster-as-unit CP-SAT solver."""

from __future__ import annotations

import json
from pathlib import Path

from ortools.sat.python import cp_model

from app.plans import buffer as app_buffer
from app.plans import cluster_solver
from app.plans.generator import OrToolsCpSatPlanGenerator
from tests.support.plan_checker import (
    assert_plan_ok,
    buffer_share as checker_buffer_share,
    check_plan,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_DIR = REPO_ROOT / "contracts" / "examples"
EDGE_DIR = Path(__file__).resolve().parent / "fixtures"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_buffer_share_matches_checker() -> None:
    for n, buf in [(3, 0), (3, 2), (3, 4), (25, 10), (1, 1), (0, 5)]:
        tables = [{"id": f"t{i}"} for i in range(1, n + 1)]
        assert app_buffer.buffer_share(tables, buf) == checker_buffer_share(tables, buf)


def test_small_fixture_solves_and_clusters_intact() -> None:
    prob = _load(EXAMPLES_DIR / "problem-input-small.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["stats"]["clusterSplits"] == []
    assert plan["stats"]["solver"] == "cpsat"
    assert plan["unseated"] == []

    # Every cluster has all seated members at one table.
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    for c in prob["clusters"]:
        tables = {by_guest[m] for m in c["memberIds"] if m in by_guest}
        assert len(tables) <= 1

    # CP-SAT result is never worse than greedy on the same objective.
    greedy = cluster_solver.greedy_place(prob, seed=1)
    assert plan["stats"]["objective"] <= greedy["stats"]["objective"]


def test_250_fixture_solves_and_respects_buffer_and_clusters() -> None:
    prob = _load(EXAMPLES_DIR / "problem-input-250.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["stats"]["clusterSplits"] == []

    # Oversized cluster c_1 is explicitly unseated with cluster_larger_than_table in RS-2.
    assert "cluster_larger_than_table" in plan["stats"]["notes"]
    oversized = next(c for c in prob["clusters"] if c["id"] == "c_1")
    for mid in oversized["memberIds"]:
        assert mid in plan["unseated"]
        assert "cluster_larger_than_table" in plan["unseatedReasons"][mid]


def test_generator_dispatch_routes_cluster_problem() -> None:
    prob = _load(EXAMPLES_DIR / "problem-input-small.json")
    plan = OrToolsCpSatPlanGenerator().generate(prob)
    assert isinstance(plan, dict)
    assert_plan_ok(prob, plan)


def test_greedy_fallback_when_cpsat_returns_unknown(monkeypatch) -> None:
    prob = _load(EXAMPLES_DIR / "problem-input-small.json")

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["stats"]["solver"] == "greedy_fallback"
    assert plan["stats"]["status"] == "timeout"


def test_determinism_with_same_seed() -> None:
    prob = _load(EXAMPLES_DIR / "problem-input-small.json")
    p1 = cluster_solver.solve_problem(prob, seed=7, workers=1)
    p2 = cluster_solver.solve_problem(prob, seed=7, workers=1)
    assert p1["assignments"] == p2["assignments"]
    assert p1["unseated"] == p2["unseated"]
    assert p1["stats"]["objective"] == p2["stats"]["objective"]
    assert p1["stats"]["solver"] == p2["stats"]["solver"]


def test_priority_normal_beats_low_for_single_seat() -> None:
    prob = {
        "eventId": "e_prio",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            {"id": "t1", "label": "T1", "seats": 1, "tags": [], "position": {"x": 0.5, "y": 0.5}}
        ],
        "guests": [
            {"id": "g_low", "name": "Low Guest", "age": 30, "priority": "low", "familySide": None, "vipTier": 0, "wheelchair": False},
            {"id": "g_norm", "name": "Normal Guest", "age": 30, "priority": "normal", "familySide": "bride", "vipTier": 0, "wheelchair": False},
        ],
        "clusters": [
            {"id": "s_g_low", "memberIds": ["g_low"], "needs": {"wheelchair": False, "elders": False, "kids": False}, "pinnedTableId": None, "closed": False},
            {"id": "s_g_norm", "memberIds": ["g_norm"], "needs": {"wheelchair": False, "elders": False, "kids": False}, "pinnedTableId": None, "closed": False},
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    seated = {a["memberId"] for a in plan["assignments"]}
    assert seated == {"g_norm"}
    assert plan["unseated"] == ["g_low"]


def test_keep_apart_inside_cluster_reports_note_without_crash() -> None:
    prob = _load(EDGE_DIR / "edge-keepapart-conflict.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert "keep_apart_inside_cluster" in plan["stats"]["notes"]
    assert "g_1" in plan["stats"]["notes"] and "g_2" in plan["stats"]["notes"]
    # Per RS-3 Part E: reported keep_apart_inside_cluster is a soft_note, not a violation.
    result = check_plan(prob, plan)
    assert result.ok is True
    assert any("keep_apart_inside_cluster" in n for n in result.soft_notes)


def test_feud_separated_when_spare_capacity_exists() -> None:
    prob = {
        "eventId": "e_feud",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            {"id": "t1", "label": "T1", "seats": 4, "tags": [], "position": {"x": 0.2, "y": 0.5}},
            {"id": "t2", "label": "T2", "seats": 4, "tags": [], "position": {"x": 0.8, "y": 0.5}},
        ],
        "guests": [
            {"id": "g_1", "name": "A", "age": 30, "priority": "normal", "familySide": "bride", "vipTier": 0, "wheelchair": False},
            {"id": "g_2", "name": "B", "age": 30, "priority": "normal", "familySide": "groom", "vipTier": 0, "wheelchair": False},
        ],
        "clusters": [
            {"id": "s_g_1", "memberIds": ["g_1"], "needs": {"wheelchair": False, "elders": False, "kids": False}, "pinnedTableId": None, "closed": False},
            {"id": "s_g_2", "memberIds": ["g_2"], "needs": {"wheelchair": False, "elders": False, "kids": False}, "pinnedTableId": None, "closed": False},
        ],
        "constraints": [
            {"id": "k1", "type": "feud", "memberIds": ["g_1", "g_2"]},
        ],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_1"] != by_guest["g_2"]
