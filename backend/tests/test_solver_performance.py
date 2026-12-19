"""RS-11a determinism, stopping-rule, and baseline-objective tests."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path

import pytest

from app.plans import cluster_solver
from tests.support.plan_checker import assert_plan_ok

REPO_ROOT = Path(__file__).resolve().parents[2]
S1_DIR = REPO_ROOT / "backend" / "tests" / "fixtures" / "s1"
EDGE_DIR = Path(__file__).resolve().parent / "fixtures"

_SKIP_SLOW = os.environ.get("SKIP_SLOW", "").lower() in {"1", "true", "yes"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical_plan(plan: dict) -> str:
    """Serialize deterministic fields (excluding random id and wall timings)."""
    slim = {
        "eventId": plan["eventId"],
        "version": plan["version"],
        "basedOnRevision": plan["basedOnRevision"],
        "assignments": plan["assignments"],
        "unseated": plan["unseated"],
        "unseatedReasons": plan["unseatedReasons"],
        "status": plan["stats"]["status"],
        "objective": plan["stats"]["objective"],
        "solver": plan["stats"]["solver"],
        "clusterSplits": plan["stats"]["clusterSplits"],
    }
    return json.dumps(slim, sort_keys=True)


def test_small_and_oversized_byte_identical_and_exact_optima() -> None:
    # Expected baseline optima recorded in RS-11a Part A sweep.
    cases = [
        (S1_DIR / "problem-input-small.json", 10027.0),
        (EDGE_DIR / "edge-oversized-cluster.json", 20016.0),
        (EDGE_DIR / "edge-buffer-tight.json", 1024.0),
    ]
    for path, expected_obj in cases:
        prob = _load(path)
        p1 = cluster_solver.solve_problem(prob, seed=1, workers=1)
        p2 = cluster_solver.solve_problem(prob, seed=1, workers=1)
        assert_plan_ok(prob, p1)
        assert _canonical_plan(p1) == _canonical_plan(p2)
        assert p1["stats"]["objective"] == expected_obj


@pytest.mark.skipif(_SKIP_SLOW, reason="SKIP_SLOW is set")
def test_250_determinism_across_wall_caps_and_exact_optimum() -> None:
    # Expected baseline optimum recorded in RS-11a Part A sweep: 20200.0
    prob = _load(S1_DIR / "problem-input-250.json")
    p1 = cluster_solver.solve_problem(prob, seed=1, time_limit_sec=15.0, workers=1)
    p2 = cluster_solver.solve_problem(prob, seed=1, time_limit_sec=60.0, workers=1)
    assert_plan_ok(prob, p1)
    assert_plan_ok(prob, p2)
    assert p1["stats"]["objective"] == 20200.0
    assert _canonical_plan(p1) == _canonical_plan(p2)


def test_short_wall_cap_stays_valid_and_never_worse_than_greedy() -> None:
    prob = _load(S1_DIR / "problem-input-250.json")
    greedy = cluster_solver.greedy_place(prob, seed=1)
    plan = cluster_solver.solve_problem(prob, seed=1, time_limit_sec=1.0, workers=1)
    assert_plan_ok(prob, plan)
    assert plan["stats"]["objective"] <= greedy["stats"]["objective"]
    assert (
        "stopped_by_time_cap" in plan["stats"]["notes"]
        or plan["stats"]["solver"] == "greedy_fallback"
        or plan["stats"]["status"] == "optimal"
    )


@pytest.mark.skipif(_SKIP_SLOW, reason="SKIP_SLOW is set")
def test_250_without_oversized_cluster_never_worse_than_greedy() -> None:
    prob = deepcopy(_load(S1_DIR / "problem-input-250.json"))
    prob["eventId"] = "e_variant_250_no_oversized"
    prob["settings"]["bufferSeats"] = 0
    c1 = next(c for c in prob["clusters"] if c["id"] == "c_000000000001")
    c1["id"] = "c_000000000101"
    c1["memberIds"] = c1["memberIds"][:6]
    prob["clusters"].insert(
        prob["clusters"].index(c1) + 1,
        {
            "id": "c_000000000102",
            "memberIds": ["g_000000000007", "g_000000000008", "g_000000000009", "g_000000000010", "g_000000000011", "g_000000000012"],
            "needs": deepcopy(c1["needs"]),
            "pinnedTableId": None,
            "closed": False,
        },
    )

    greedy = cluster_solver.greedy_place(prob, seed=1)
    plan = cluster_solver.solve_problem(prob, seed=1, time_limit_sec=15.0, workers=1)

    assert_plan_ok(prob, plan)
    assert plan["stats"]["objective"] <= greedy["stats"]["objective"]
