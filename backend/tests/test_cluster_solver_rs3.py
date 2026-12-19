"""RS-3 tests: needs-tag preferences, priority dominance, hard pins, and checker updates."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from ortools.sat.python import cp_model

from app.plans import cluster_solver
from tests.support.plan_checker import assert_plan_ok, check_plan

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


def _table(tid: str, seats: int, tags: list[str], x: float = 0.2, y: float = 0.5) -> dict:
    return {"id": tid, "label": tid.upper(), "seats": seats, "tags": tags, "position": {"x": x, "y": y}}


def test_priority_dominance_constant_guard() -> None:
    # One normal unseated penalty strictly outweighs 1000 low unseated penalties.
    assert cluster_solver._W_UNSEATED_NORMAL > 1_000 * cluster_solver._W_UNSEATED_LOW


def test_low_in_larger_cluster_never_displaces_normal() -> None:
    # 1 table of 3 seats: 1 normal singleton vs 1 low cluster of 3.
    prob = {
        "eventId": "e_low_big",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [_table("t1", 3, [])],
        "guests": [
            _guest("g_norm", priority="normal"),
            _guest("g_l1", priority="low"),
            _guest("g_l2", priority="low"),
            _guest("g_l3", priority="low"),
        ],
        "clusters": [
            _cluster("s_g_norm", ["g_norm"]),
            _cluster("c_low3", ["g_l1", "g_l2", "g_l3"]),
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    seated = {a["memberId"] for a in plan["assignments"]}
    assert seated == {"g_norm"}


def test_buffer_tight_low_guests_use_buffer_seats() -> None:
    prob = _load(EDGE_DIR / "edge-buffer-tight.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    guest_prio = {g["id"]: g["priority"] for g in prob["guests"]}
    seated_low = [a["memberId"] for a in plan["assignments"] if guest_prio[a["memberId"]] == "low"]
    assert len(seated_low) == 4  # all 4 buffer seats filled by low guests
    assert len(plan["unseated"]) == 2
    assert all(guest_prio[gid] == "low" for gid in plan["unseated"])


def test_edge_pinned_passes_and_unseats_impossible_cluster() -> None:
    prob = _load(EDGE_DIR / "edge-pinned.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_000000000001"] == "t_000001"
    assert by_guest["g_000000000002"] == "t_000002"
    assert by_guest["g_000000000003"] == "t_000002"
    assert by_guest["g_000000000004"] == "t_000002"
    assert by_guest["g_000000000005"] == "t_000002"
    for gid in ("g_000000000006", "g_000000000007", "g_000000000008", "g_000000000009", "g_000000000010", "g_000000000011"):
        assert gid in plan["unseated"]
        assert "pin_exceeds_capacity" in plan["unseatedReasons"][gid]


def test_pin_unknown_id_produces_note_not_crash() -> None:
    prob = _load(S1_DIR / "problem-input-small.json")
    prob["pinnedAssignments"] = [
        {"guestId": "g_missing", "tableId": "t1"},
        {"guestId": "g_1", "tableId": "t_missing"},
    ]
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert "pin_unknown_id" in plan["stats"]["notes"]


def test_pins_span_tables_provisional_and_cluster_splits() -> None:
    prob = {
        "eventId": "e_span",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [_table("t1", 4, [], 0.2, 0.5), _table("t2", 4, [], 0.28, 0.5)],
        "guests": [_guest("g_1"), _guest("g_2"), _guest("g_3")],
        "clusters": [_cluster("c_span", ["g_1", "g_2", "g_3"])],
        "constraints": [],
        "pinnedAssignments": [
            {"guestId": "g_1", "tableId": "t1"},
            {"guestId": "g_2", "tableId": "t2"},
        ],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_1"] == "t1"
    assert by_guest["g_2"] == "t2"
    assert by_guest["g_3"] in {"t1", "t2"}
    assert "c_span" in plan["stats"]["clusterSplits"]
    assert "pins_span_tables" in plan["stats"]["notes"]


def test_wheelchair_cluster_lands_on_accessible_and_two_wc_compete_safely() -> None:
    prob = _load(EDGE_DIR / "edge-wheelchair-one-accessible.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_000000000001"] == "t_000001"  # accessible

    # Two wheelchair clusters of 4 competing for ONE accessible table of 4.
    compete = {
        "eventId": "e_wc2",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [_table("t1", 4, ["accessible"], 0.2, 0.5), _table("t2", 4, [], 0.8, 0.5)],
        "guests": [_guest(f"g_{i}", wheelchair=(i in (1, 5))) for i in range(1, 9)],
        "clusters": [
            _cluster("c_wc1", ["g_1", "g_2", "g_3", "g_4"], wheelchair=True),
            _cluster("c_wc2", ["g_5", "g_6", "g_7", "g_8"], wheelchair=True),
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }
    p2 = cluster_solver.solve_problem(compete, seed=1, workers=1)
    assert_plan_ok(compete, p2)
    assert p2["unseated"] == []


def test_elders_warm_senior_age_and_kids_tag_preferences() -> None:
    prob = {
        "eventId": "e_tags",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 0},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [
            _table("t1", 4, [], 0.2, 0.5),
            _table("t2", 4, ["warm"], 0.5, 0.5),
            _table("t3", 4, ["kids"], 0.8, 0.5),
        ],
        "guests": [
            _guest("g_senior", age=65),  # senior without cluster elders flag
            _guest("g_kid", age=6),
            _guest("g_plain", age=30),
        ],
        "clusters": [
            _cluster("s_senior", ["g_senior"], elders=False),
            _cluster("s_kid", ["g_kid"], kids=True),
            _cluster("s_plain", ["g_plain"]),
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    assert_plan_ok(prob, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest["g_senior"] == "t2"
    assert by_guest["g_kid"] == "t3"


def test_checker_keep_apart_inside_cluster_reported_vs_unreported() -> None:
    prob = _load(EDGE_DIR / "edge-keepapart-conflict.json")
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    # Reported in notes -> PASS with soft_note
    res_ok = check_plan(prob, plan)
    assert res_ok.ok is True
    assert any("keep_apart_inside_cluster" in n for n in res_ok.soft_notes)

    # Strip the note -> FAIL with keep_apart violation
    plan_silent = copy.deepcopy(plan)
    plan_silent["stats"]["notes"] = "Seated 4 guest(s) across 1 table(s)."
    res_bad = check_plan(prob, plan_silent)
    assert res_bad.ok is False
    assert any(v.code == "keep_apart" for v in res_bad.violations)


def test_checker_buffer_excludes_pinned_guests() -> None:
    prob = {
        "eventId": "e_bufpin",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 1},
        "params": {"timeLimitSec": 5, "seed": 1},
        "tables": [_table("t1", 2, [])],
        "guests": [_guest("g_1"), _guest("g_2")],
        "clusters": [_cluster("s_1", ["g_1"]), _cluster("s_2", ["g_2"])],
        "constraints": [],
        "pinnedAssignments": [{"guestId": "g_1", "tableId": "t1"}],
    }
    plan = cluster_solver.solve_problem(prob, seed=1, workers=1)
    # g_1 is pinned (exempt from buffer); g_2 is normal (1 <= 2 - 1 = 1).
    assert_plan_ok(prob, plan)
    assert len(plan["assignments"]) == 2


def test_determinism_and_fallback_with_pins(monkeypatch) -> None:
    prob = _load(S1_DIR / "problem-input-small.json")
    prob["pinnedAssignments"] = [{"guestId": "g_000000000001", "tableId": "t_000001"}]
    p1 = cluster_solver.solve_problem(prob, seed=9, workers=1)
    p2 = cluster_solver.solve_problem(prob, seed=9, workers=1)
    assert p1["assignments"] == p2["assignments"]
    assert p1["unseated"] == p2["unseated"]

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    fb = cluster_solver.solve_problem(prob, seed=9, workers=1)
    assert_plan_ok(prob, fb)
    assert fb["stats"]["solver"] == "greedy_fallback"
    by_guest = {a["memberId"]: a["tableId"] for a in fb["assignments"]}
    assert by_guest["g_000000000001"] == "t_000001"
