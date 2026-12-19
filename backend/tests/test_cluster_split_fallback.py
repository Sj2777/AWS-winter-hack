"""Focused tests for the post-solve split fallback."""

from __future__ import annotations

import json
from pathlib import Path

from ortools.sat.python import cp_model

from app.plans import cluster_solver
from tests.support.plan_checker import assert_plan_ok

REPO_ROOT = Path(__file__).resolve().parents[2]


def _guest(gid: str, *, priority: str = "normal") -> dict:
    return {
        "id": gid,
        "name": gid,
        "age": 30,
        "priority": priority,
        "familySide": None,
        "vipTier": 0,
        "wheelchair": False,
    }


def _cluster(cid: str, member_ids: list[str], *, pinned_table_id: str | None = None) -> dict:
    return {
        "id": cid,
        "memberIds": member_ids,
        "needs": {"wheelchair": False, "elders": False, "kids": False},
        "pinnedTableId": pinned_table_id,
        "closed": False,
    }


def _problem(
    *,
    clusters: list[dict],
    guests: list[dict],
    pins: list[dict] | None = None,
) -> dict:
    return {
        "eventId": "e_000001",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": 3},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": [
            {
                "id": f"t_{i:06d}",
                "label": f"T{i}",
                "seats": 4,
                "tags": [],
                "position": {"x": i * 0.1, "y": 0.5},
            }
            for i in range(1, 4)
        ],
        "guests": guests,
        "clusters": clusters,
        "constraints": [],
        "pinnedAssignments": pins or [],
    }


def _force_unseated(monkeypatch) -> None:
    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    def _all_unseated(clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices):  # noqa: ARG001
        del tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, split_indices
        return cluster_solver._Solution(
            whole_placement={c_idx: None for c_idx in whole_indices},
            split_quotas={},
            split_anchors={},
        )

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    monkeypatch.setattr(cluster_solver, "_greedy_place_prepared", _all_unseated)


def test_split_fallback_seats_cluster_that_fits_no_table_whole(monkeypatch) -> None:
    _force_unseated(monkeypatch)
    guest_ids = [f"g_{i:012d}" for i in range(1, 12)]
    clusters = [
        _cluster("c_000000000001", guest_ids[:4]),
        _cluster("c_000000000002", guest_ids[4:8]),
        _cluster("c_000000000003", guest_ids[8:]),
    ]
    problem = _problem(clusters=clusters, guests=[_guest(gid) for gid in guest_ids])
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert "c_000000000001" in plan["stats"]["clusterSplits"]
    assert "split_fallback:c_000000000001" in plan["stats"]["notes"]
    assert all(gid in {a["memberId"] for a in plan["assignments"]} for gid in guest_ids[:4])


def test_split_fallback_leaves_cluster_unseated_when_even_split_cannot_fit(monkeypatch) -> None:
    _force_unseated(monkeypatch)
    guest_ids = [f"g_{i:012d}" for i in range(1, 14)]
    pinned = [
        {"guestId": guest_ids[i], "tableId": f"t_{(i // 3) + 1:06d}"}
        for i in range(9)
    ]
    clusters = [
        _cluster(f"c_{i:012d}", [guest_ids[i]]) for i in range(9)
    ] + [_cluster("c_000000000010", guest_ids[9:])]
    problem = _problem(clusters=clusters, guests=[_guest(gid) for gid in guest_ids], pins=pinned)
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert set(guest_ids[9:]).issubset(set(plan["unseated"]))
    assert "split_fallback:c_000000000010" not in plan["stats"]["notes"]


def test_split_fallback_does_not_split_pinned_cluster(monkeypatch) -> None:
    _force_unseated(monkeypatch)
    guest_ids = [f"g_{i:012d}" for i in range(1, 5)]
    clusters = [_cluster("c_000000000001", guest_ids, pinned_table_id="t_000001")]
    problem = _problem(
        clusters=clusters,
        guests=[_guest(gid) for gid in guest_ids],
    )
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert plan["stats"]["clusterSplits"] == []
    assert {a["tableId"] for a in plan["assignments"]} == {"t_000001"}


def test_split_fallback_low_priority_cluster_never_displaces(monkeypatch) -> None:
    _force_unseated(monkeypatch)
    normal_ids = [f"g_{i:012d}" for i in range(1, 5)]
    low_ids = [f"g_{i:012d}" for i in range(5, 9)]
    clusters = [
        _cluster("c_000000000001", normal_ids),
        _cluster("c_000000000002", low_ids),
    ]
    problem = _problem(
        clusters=clusters,
        guests=[_guest(gid) for gid in normal_ids]
        + [_guest(gid, priority="low") for gid in low_ids],
    )
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    seated = {a["memberId"] for a in plan["assignments"]}
    assert set(normal_ids).issubset(seated)
    assert set(low_ids).issubset(set(plan["unseated"]))


def test_low_buffer_guest_does_not_reduce_free_normal_seats(monkeypatch) -> None:
    normal_ids = [f"g_{i:012d}" for i in range(1, 6)]
    low_id = "g_000000000006"
    clusters = [
        _cluster("c_000000000001", normal_ids),
        _cluster("c_000000000002", [low_id]),
    ]
    problem = _problem(
        clusters=clusters,
        guests=[_guest(gid) for gid in normal_ids]
        + [_guest(low_id, priority="low")],
    )

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    def _low_seated(clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices):  # noqa: ARG001
        del tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, split_indices
        return cluster_solver._Solution(
            whole_placement={0: None, 1: 0},
            split_quotas={},
            split_anchors={},
        )

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    monkeypatch.setattr(cluster_solver, "_greedy_place_prepared", _low_seated)
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert set(normal_ids).issubset({a["memberId"] for a in plan["assignments"]})
    assert low_id in {a["memberId"] for a in plan["assignments"]}


def test_relocates_low_squatters_into_free_buffer_seats(monkeypatch) -> None:
    normal_ids = [f"g_{i:012d}" for i in range(1, 5)]
    low_ids = [f"g_{i:012d}" for i in range(5, 7)]
    clusters = [
        _cluster("c_000000000001", normal_ids),
        _cluster("s_g_000000000005", [low_ids[0]]),
        _cluster("s_g_000000000006", [low_ids[1]]),
    ]
    problem = _problem(
        clusters=clusters,
        guests=[_guest(gid) for gid in normal_ids]
        + [_guest(gid, priority="low") for gid in low_ids],
    )
    problem["settings"]["bufferSeats"] = 3
    problem["tables"][0]["seats"] = 6
    problem["tables"][1]["seats"] = 6
    problem["tables"][2]["seats"] = 6
    problem["tables"][0]["position"]["x"] = 0.1
    problem["tables"][1]["position"]["x"] = 0.2
    problem["tables"][2]["position"]["x"] = 0.3

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    def _low_squat(clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices):  # noqa: ARG001
        del tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, split_indices
        return cluster_solver._Solution(
            whole_placement={0: None, 1: 0, 2: 0},
            split_quotas={},
            split_anchors={},
        )

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    monkeypatch.setattr(cluster_solver, "_greedy_place_prepared", _low_squat)
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert set(normal_ids).issubset({a["memberId"] for a in plan["assignments"]})
    assert set(low_ids).issubset({a["memberId"] for a in plan["assignments"]})
    assert "low_relocated:" in plan["stats"]["notes"]
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest[low_ids[0]] == "t_000002"
    assert by_guest[low_ids[1]] == "t_000001"


def test_pinned_low_guest_not_relocated(monkeypatch) -> None:
    normal_ids = [f"g_{i:012d}" for i in range(1, 5)]
    low_id = "g_000000000005"
    clusters = [
        _cluster("c_000000000001", normal_ids),
        _cluster("s_g_000000000005", [low_id]),
    ]
    problem = _problem(
        clusters=clusters,
        guests=[_guest(gid) for gid in normal_ids]
        + [_guest(low_id, priority="low")],
        pins=[{"guestId": low_id, "tableId": "t_000001"}],
    )
    problem["settings"]["bufferSeats"] = 3
    problem["tables"][0]["seats"] = 6
    problem["tables"][1]["seats"] = 6
    problem["tables"][2]["seats"] = 6

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    def _low_squat(clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices):  # noqa: ARG001
        del tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, split_indices
        return cluster_solver._Solution(
            whole_placement={0: None, 1: 0},
            split_quotas={},
            split_anchors={},
        )

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    monkeypatch.setattr(cluster_solver, "_greedy_place_prepared", _low_squat)
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert next(a for a in plan["assignments"] if a["memberId"] == low_id)["tableId"] == "t_000001"
    assert "low_relocated:" not in plan["stats"]["notes"]


def test_keep_apart_low_guest_not_relocated_into_violation(monkeypatch) -> None:
    normal_ids = [f"g_{i:012d}" for i in range(1, 5)]
    low_id = "g_000000000005"
    other_low_id = "g_000000000007"
    keep_id = "g_000000000006"
    clusters = [
        _cluster("c_000000000001", normal_ids),
        _cluster("s_g_000000000005", [low_id]),
        _cluster("s_g_000000000006", [keep_id]),
        _cluster("s_g_000000000007", [other_low_id]),
    ]
    problem = _problem(
        clusters=clusters,
        guests=[_guest(gid) for gid in normal_ids]
        + [_guest(low_id, priority="low"), _guest(keep_id), _guest(other_low_id, priority="low")],
    )
    problem["settings"]["bufferSeats"] = 3
    problem["constraints"] = [
        {"id": "c_000001", "type": "keep_apart", "memberIds": [low_id, keep_id]}
    ]
    problem["tables"][0]["seats"] = 6
    problem["tables"][1]["seats"] = 6
    problem["tables"][2]["seats"] = 6
    problem["tables"][0]["position"]["x"] = 0.1
    problem["tables"][1]["position"]["x"] = 0.2
    problem["tables"][2]["position"]["x"] = 0.3

    def _fake_solve(self, model):  # noqa: ARG001
        return cp_model.UNKNOWN

    def _low_squat(clusters, tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, whole_indices, split_indices):  # noqa: ARG001
        del tables, nbrs_idx, keep_apart_pairs, feud_pairs, fixed, split_indices
        return cluster_solver._Solution(
            whole_placement={0: None, 1: 0, 2: 1, 3: 0},
            split_quotas={},
            split_anchors={},
        )

    monkeypatch.setattr(cp_model.CpSolver, "solve", _fake_solve)
    monkeypatch.setattr(cluster_solver, "_greedy_place_prepared", _low_squat)
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    by_guest = {a["memberId"]: a["tableId"] for a in plan["assignments"]}
    assert by_guest[low_id] != by_guest[keep_id]
    assert by_guest[low_id] == "t_000003"


def test_no_relocation_when_no_normal_cluster_unseated(monkeypatch) -> None:
    problem = _problem(
        clusters=[
            _cluster("c_000000000001", ["g_000000000001"]),
            _cluster("s_g_000000000002", ["g_000000000002"]),
        ],
        guests=[
            _guest("g_000000000001"),
            _guest("g_000000000002", priority="low"),
        ],
    )
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)
    assert "low_relocated:" not in plan["stats"]["notes"]


def test_contract_250_fixture_seats_all_guests_possible() -> None:
    path = REPO_ROOT / "contracts" / "examples" / "problem-input-250.json"
    problem = json.loads(path.read_text(encoding="utf-8"))
    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)

    assert_plan_ok(problem, plan)
    assert len(plan["assignments"]) == 230
    assert len(plan["unseated"]) == 20


def test_contract_250_singleton_low_variant() -> None:
    path = REPO_ROOT / "contracts" / "examples" / "problem-input-250.json"
    problem = json.loads(path.read_text(encoding="utf-8"))
    low_cluster = next(
        c
        for c in problem["clusters"]
        if c["id"] == "c_000000000019"
    )
    low_members = list(low_cluster["memberIds"])
    problem["clusters"] = [
        c
        for c in problem["clusters"]
        if c["id"] != "c_000000000019"
    ]
    problem["clusters"].extend(
        {
            "id": f"s_{guest_id}",
            "memberIds": [guest_id],
            "needs": {"wheelchair": False, "elders": False, "kids": False},
            "pinnedTableId": None,
            "closed": False,
        }
        for guest_id in low_members
    )

    plan = cluster_solver.solve_problem(problem, seed=1, workers=1)
    assert_plan_ok(problem, plan)
    assert len(plan["assignments"]) == 250
    assert plan["unseated"] == []
    assert "low_relocated:" in plan["stats"]["notes"]
