"""Tests for RS-1 edge fixtures, hard-rule plan checker, and naive solver."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tests.support.naive_solver import solve_naive
from tests.support.plan_checker import (
    assert_plan_ok,
    buffer_share,
    check_plan,
)
# Isolated import of the temporary mirror model from RS-0.
# Replace this single line with the real ProblemInput import when Step 0 stubs land.
from tests.test_problem_input_fixtures import _RedesignProblemInput as ProblemInputModel

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_DIR = REPO_ROOT / "contracts" / "examples"
EDGE_DIR = Path(__file__).resolve().parent / "fixtures"

EDGE_FIXTURES = [
    "edge-oversized-cluster.json",
    "edge-buffer-tight.json",
    "edge-wheelchair-one-accessible.json",
    "edge-pinned.json",
    "edge-keepapart-conflict.json",
]


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# --- buffer_share unit tests ------------------------------------------------


def test_buffer_share_10_over_25() -> None:
    tables = [{"id": f"t{i}"} for i in range(1, 26)]
    shares = buffer_share(tables, 10)
    assert sum(shares.values()) == 10
    assert [shares[f"t{i}"] for i in range(1, 11)] == [1] * 10
    assert [shares[f"t{i}"] for i in range(11, 26)] == [0] * 15


def test_buffer_share_zero() -> None:
    tables = [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}]
    assert buffer_share(tables, 0) == {"t1": 0, "t2": 0, "t3": 0}


def test_buffer_share_not_divisible() -> None:
    tables = [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}]
    assert buffer_share(tables, 4) == {"t1": 2, "t2": 1, "t3": 1}


# --- Edge fixture validation ------------------------------------------------


@pytest.mark.parametrize("filename", EDGE_FIXTURES)
def test_edge_fixture_validates_against_problem_input(filename: str) -> None:
    data = _load(EDGE_DIR / filename)
    ProblemInputModel.model_validate(data)


# --- RS-0 plan-output.json passes checker -----------------------------------


def test_rs0_plan_output_passes_checker() -> None:
    prob = _load(EXAMPLES_DIR / "problem-input-small.json")
    plan = _load(EXAMPLES_DIR / "plan-output.json")
    assert_plan_ok(prob, plan)


# --- Naive solver + checker across all fixtures -----------------------------


@pytest.mark.parametrize(
    "fixture_path",
    [
        EXAMPLES_DIR / "problem-input-small.json",
        EXAMPLES_DIR / "problem-input-250.json",
        EDGE_DIR / "edge-oversized-cluster.json",
        EDGE_DIR / "edge-buffer-tight.json",
        EDGE_DIR / "edge-wheelchair-one-accessible.json",
        EDGE_DIR / "edge-pinned.json",
        EDGE_DIR / "edge-keepapart-conflict.json",
    ],
    ids=lambda p: p.name,
)
def test_naive_solver_passes_checker(fixture_path: Path) -> None:
    prob = _load(fixture_path)
    plan = solve_naive(prob)
    assert_plan_ok(prob, plan)


def test_oversized_cluster_is_split_and_reported() -> None:
    prob = _load(EDGE_DIR / "edge-oversized-cluster.json")
    plan = solve_naive(prob)
    assert_plan_ok(prob, plan)
    assert "c_big" in plan["stats"]["clusterSplits"]
    assert plan["unseated"] == []


def test_buffer_tight_leaves_excess_low_guests_unseated() -> None:
    prob = _load(EDGE_DIR / "edge-buffer-tight.json")
    plan = solve_naive(prob)
    assert_plan_ok(prob, plan)
    guest_prio = {g["id"]: g["priority"] for g in prob["guests"]}
    unseated_prios = {guest_prio[g] for g in plan["unseated"]}
    assert len(plan["unseated"]) >= 2
    assert unseated_prios == {"low"}


def test_pinned_fixture_honors_fit_and_unseats_impossible() -> None:
    prob = _load(EDGE_DIR / "edge-pinned.json")
    plan = solve_naive(prob)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_1"] == "t1"
    assert by_guest["g_2"] == "t2"
    assert by_guest["g_3"] == "t2"
    assert by_guest["g_4"] == "t2"
    assert by_guest["g_5"] == "t2"
    for gid in ("g_6", "g_7", "g_8", "g_9", "g_10", "g_11"):
        assert gid in plan["unseated"]
        assert plan["unseatedReasons"][gid]


def test_keepapart_conflict_does_not_crash_and_reports_conflict() -> None:
    prob = _load(EDGE_DIR / "edge-keepapart-conflict.json")
    plan = solve_naive(prob)
    assert_plan_ok(prob, plan)
    assert plan["unseated"], "expected at least one conflicting guest to be unseated"
    reason_text = " ".join(plan["unseatedReasons"].values()).lower()
    notes_text = plan["stats"]["notes"].lower()
    assert "conflict" in reason_text or "keep_apart" in reason_text
    assert "conflict" in notes_text


# --- Negative tests: every violation code -----------------------------------


def _base_small() -> tuple[dict, dict]:
    return (
        _load(EXAMPLES_DIR / "problem-input-small.json"),
        _load(EXAMPLES_DIR / "plan-output.json"),
    )


def _codes(prob: dict, plan: dict, *, allow_split_clusters: bool = True) -> set[str]:
    return {v.code for v in check_plan(prob, plan, allow_split_clusters=allow_split_clusters).violations}


def test_violation_unknown_guest() -> None:
    prob, plan = _base_small()
    plan["assignments"].append({"memberId": "g_999", "tableId": "t3", "tentative": False})
    assert "unknown_guest" in _codes(prob, plan)


def test_violation_unknown_table() -> None:
    prob, plan = _base_small()
    plan["assignments"][0]["tableId"] = "t999"
    assert "unknown_table" in _codes(prob, plan)


def test_violation_duplicate_assignment() -> None:
    prob, plan = _base_small()
    plan["assignments"].append(copy.deepcopy(plan["assignments"][0]))
    assert "duplicate_assignment" in _codes(prob, plan)


def test_violation_missing_guest_and_both_assigned_unseated() -> None:
    prob, plan = _base_small()
    removed = plan["assignments"].pop()
    assert "missing_guest" in _codes(prob, plan)

    prob2, plan2 = _base_small()
    plan2["unseated"].append(plan2["assignments"][0]["memberId"])
    plan2["unseatedReasons"][plan2["assignments"][0]["memberId"]] = "dup"
    assert "missing_guest" in _codes(prob2, plan2)
    assert removed["memberId"]


def test_violation_unseated_without_reason() -> None:
    prob, plan = _base_small()
    item = plan["assignments"].pop()
    plan["unseated"].append(item["memberId"])
    assert "unseated_without_reason" in _codes(prob, plan)


def test_violation_capacity() -> None:
    prob, plan = _base_small()
    # Move g_11 onto t1 (already has 5 guests, seats=5 -> 6 > 5).
    for a in plan["assignments"]:
        if a["memberId"] == "g_11":
            a["tableId"] = "t1"
    assert "capacity" in _codes(prob, plan)


def test_violation_buffer() -> None:
    prob, plan = _base_small()
    # Move g_11 (normal) onto t2 (already 4 normal, normal_cap = 5 - 1 = 4 -> 5 > 4).
    for a in plan["assignments"]:
        if a["memberId"] == "g_11":
            a["tableId"] = "t2"
    assert "buffer" in _codes(prob, plan)


def test_violation_keep_apart() -> None:
    prob, plan = _base_small()
    # k1 keeps g_1 and g_8 apart; put g_8 at t1 with g_1.
    for a in plan["assignments"]:
        if a["memberId"] == "g_8":
            a["tableId"] = "t1"
    assert "keep_apart" in _codes(prob, plan)


def test_violation_pins_guest_and_cluster() -> None:
    prob, plan = _base_small()
    prob["pinnedAssignments"] = [{"guestId": "g_11", "tableId": "t2"}]
    assert "pins" in _codes(prob, plan)

    prob2, plan2 = _base_small()
    prob2["clusters"][0]["pinnedTableId"] = "t3"
    assert "pins" in _codes(prob2, plan2)


def test_violation_cluster_split_unlisted_disallowed_and_stale() -> None:
    prob, plan = _base_small()
    # Split c_3 (g_9, g_10) across t3 and t2 without listing it.
    for a in plan["assignments"]:
        if a["memberId"] == "g_10":
            a["tableId"] = "t2"
    assert "cluster_split" in _codes(prob, plan)

    # Listed, but allow_split_clusters=False.
    plan["stats"]["clusterSplits"] = ["c_3"]
    assert "cluster_split" in _codes(prob, plan, allow_split_clusters=False)

    # Stale entry when no cluster is split.
    prob2, plan2 = _base_small()
    plan2["stats"]["clusterSplits"] = ["c_1"]
    assert "cluster_split" in _codes(prob2, plan2)
