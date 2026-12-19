"""Focused tests for cluster-aware readiness."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.models import Plan, Readiness, ReadinessCode
from app.domain.services.readiness import compute_readiness_clusters

REPO_ROOT = Path(__file__).resolve().parents[2]


def _table(tid: str, seats: int = 10, tags: list[str] | None = None) -> dict:
    return {
        "id": tid,
        "label": tid,
        "seats": seats,
        "tags": tags or [],
        "position": {"x": 0.5, "y": 0.5},
    }


def _guest(gid: str, *, age: int = 30, wheelchair: bool = False) -> dict:
    return {
        "id": gid,
        "name": gid,
        "age": age,
        "priority": "normal",
        "familySide": None,
        "vipTier": 0,
        "wheelchair": wheelchair,
    }


def _cluster(cid: str, member_ids: list[str]) -> dict:
    return {
        "id": cid,
        "memberIds": member_ids,
        "needs": {"wheelchair": False, "elders": False, "kids": False},
        "pinnedTableId": None,
        "closed": False,
    }


def _problem(
    *,
    tables: list[dict] | None = None,
    guests: list[dict] | None = None,
    clusters: list[dict] | None = None,
    buffer_seats: int = 0,
) -> dict:
    return {
        "eventId": "e_000001",
        "revision": 1,
        "version": 1,
        "settings": {"seniorAge": 60, "bufferSeats": buffer_seats},
        "params": {"timeLimitSec": 15, "seed": 1},
        "tables": tables if tables is not None else [_table("t_000001")],
        "guests": guests if guests is not None else [_guest("g_000000000001")],
        "clusters": clusters if clusters is not None else [
            _cluster("c_000000000001", ["g_000000000001"])
        ],
        "constraints": [],
        "pinnedAssignments": [],
    }


def _codes(problem: dict, **kwargs) -> set[str]:
    return {
        issue.code
        for issue in compute_readiness_clusters(
            problem, contract_only=False, **kwargs
        ).issues
    }


def test_no_tables_code() -> None:
    assert "no_tables" in _codes(_problem(tables=[]))


def test_no_guests_code() -> None:
    assert "no_guests" in _codes(_problem(guests=[], clusters=[]))


def test_over_capacity_code() -> None:
    problem = _problem(
        tables=[_table("t_000001", 2)],
        guests=[_guest(f"g_{i:012d}") for i in range(1, 4)],
        clusters=[
            _cluster("c_000000000001", [f"g_{i:012d}" for i in range(1, 4)])
        ],
    )
    assert "over_capacity" in _codes(problem)


def test_expected_guests_mismatch_code() -> None:
    assert "expected_guests_mismatch" in _codes(
        _problem(), expected_guests=2
    )


def test_no_accessible_tables_code() -> None:
    problem = _problem(guests=[_guest("g_000000000001", wheelchair=True)])
    assert "no_accessible_tables" in _codes(problem)


def test_cluster_larger_than_table_code() -> None:
    problem = _problem(
        tables=[_table("t_000001", 2)],
        guests=[_guest(f"g_{i:012d}") for i in range(1, 4)],
        clusters=[
            _cluster("c_000000000001", [f"g_{i:012d}" for i in range(1, 4)])
        ],
    )
    assert "cluster_larger_than_table" in _codes(problem)


def test_pending_queue_code() -> None:
    assert "pending_queue" in _codes(_problem(), pending_count=1)


def test_open_disputes_code() -> None:
    assert "open_disputes" in _codes(_problem(), open_disputes=1)


def test_deadline_passed_not_frozen_code() -> None:
    assert "deadline_passed_not_frozen" in _codes(
        _problem(), deadline_passed_not_frozen=True
    )


def test_latest_plan_wheelchair_issue_code() -> None:
    problem = _problem(
        tables=[
            _table("t_000001", tags=["accessible"]),
            _table("t_000002"),
        ],
        guests=[_guest("g_000000000001", wheelchair=True)],
    )
    plan = Plan.model_validate(
        {
            "id": "p_000001",
            "eventId": "e_000001",
            "version": 1,
            "basedOnRevision": 1,
            "stale": False,
            "assignments": [
                {
                    "memberId": "g_000000000001",
                    "tableId": "t_000002",
                    "tentative": False,
                }
            ],
            "unseated": [],
            "unseatedReasons": {},
            "stats": {
                "status": "optimal",
                "objective": 0,
                "solveMs": 0,
                "notes": "",
                "clusterSplits": [],
            },
        }
    )
    assert "no_accessible_tables" in _codes(problem, latest_plan=plan)


def test_unclaimed_guests_code() -> None:
    assert "unclaimed_guests" in _codes(_problem(), unclaimed_count=1)


def test_no_warm_tables_code() -> None:
    problem = _problem(guests=[_guest("g_000000000001", age=65)])
    assert "no_warm_tables" in _codes(problem)


def test_few_warm_seats_code() -> None:
    problem = _problem(
        tables=[_table("t_000001", 2, ["warm"])],
        guests=[
            _guest("g_000000000001", age=65),
            _guest("g_000000000002", age=65),
            _guest("g_000000000003", age=65),
        ],
        clusters=[
            _cluster("c_000000000001", ["g_000000000001"]),
            _cluster("c_000000000002", ["g_000000000002"]),
            _cluster("c_000000000003", ["g_000000000003"]),
        ],
    )
    assert "few_warm_seats" in _codes(problem)


def test_low_buffer_code() -> None:
    problem = _problem(
        tables=[_table("t_000001", 20)],
        guests=[_guest(f"g_{i:012d}") for i in range(1, 21)],
        clusters=[
            _cluster(f"c_{i:012d}", [f"g_{i:012d}"]) for i in range(1, 21)
        ],
    )
    assert "low_buffer" in _codes(problem)


def test_clean_problem_returns_no_issues() -> None:
    assert compute_readiness_clusters(_problem()).issues == []


@pytest.mark.parametrize("odd", [None, [], "bad", {"tables": [None], "guests": [None]}])
def test_odd_input_never_raises(odd) -> None:
    compute_readiness_clusters(odd)


def test_contract_250_does_not_report_over_capacity() -> None:
    path = REPO_ROOT / "contracts" / "examples" / "problem-input-250.json"
    problem = json.loads(path.read_text(encoding="utf-8"))
    assert "over_capacity" not in _codes(problem)


def test_contract_only_default_never_emits_extra_codes() -> None:
    problem = _problem(
        tables=[_table("t_000001", 2)],
        guests=[_guest(f"g_{i:012d}") for i in range(1, 4)],
        clusters=[
            _cluster("c_000000000001", [f"g_{i:012d}" for i in range(1, 4)])
        ],
    )
    result = compute_readiness_clusters(
        problem,
        pending_count=1,
        open_disputes=1,
        unclaimed_count=1,
        deadline_passed_not_frozen=True,
    )
    allowed = set(ReadinessCode.__args__)
    assert all(issue.code in allowed for issue in result.issues)
    Readiness.model_validate(result.model_dump(by_alias=True))


def test_contract_only_false_emits_extra_codes() -> None:
    problem = _problem(
        tables=[_table("t_000001", 2)],
        guests=[_guest(f"g_{i:012d}") for i in range(1, 4)],
        clusters=[
            _cluster("c_000000000001", [f"g_{i:012d}" for i in range(1, 4)])
        ],
    )
    result = compute_readiness_clusters(
        problem,
        pending_count=1,
        open_disputes=1,
        unclaimed_count=1,
        deadline_passed_not_frozen=True,
        contract_only=False,
    )
    assert {
        "pending_queue",
        "open_disputes",
        "unclaimed_guests",
        "deadline_passed_not_frozen",
        "cluster_larger_than_table",
    }.issubset({issue.code for issue in result.issues})
