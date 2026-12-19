"""Tests for pure redesign plan operations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.plans.plan_ops import (
    NoSeatAvailable,
    PlanMissing,
    PlanStale,
    UnknownGuest,
    UnknownTable,
    apply_move,
    build_resolve_problem,
    check_publishable,
    is_stale,
    pins_from_published,
    resolve_plan,
)
from tests.support.fake_plan_repo import FakePlanRepo
from tests.support.plan_checker import assert_plan_ok

REPO_ROOT = Path(__file__).resolve().parents[2]
S1_DIR = REPO_ROOT / "backend" / "tests" / "fixtures" / "s1"


def _load(name: str) -> dict:
    return json.loads((S1_DIR / name).read_text(encoding="utf-8"))


def test_is_stale_true_and_false() -> None:
    plan = _load("plan-output.json")
    assert is_stale(plan, 3) is False
    assert is_stale(plan, 4) is True


def test_pins_from_published_and_release() -> None:
    plan = _load("plan-output.json")
    pins = pins_from_published(plan)
    assert len(pins) == 12
    assert pins[0] == {
        "guestId": "g_000000000001",
        "tableId": "t_000001",
    }
    released = pins_from_published(plan, release=("g_000000000001",))
    assert len(released) == 11
    assert all(pin["guestId"] != "g_000000000001" for pin in released)


def test_resolve_keeps_published_guests_and_places_new_guest() -> None:
    problem = _load("problem-input-small.json")
    published = _load("plan-output.json")
    new_guest = {
        "id": "g_000000000013",
        "name": "New Guest",
        "age": 30,
        "priority": "normal",
        "familySide": None,
        "vipTier": 0,
        "wheelchair": False,
    }
    problem["guests"].append(new_guest)
    problem["clusters"].append(
        {
            "id": "s_g_000000000013",
            "memberIds": ["g_000000000013"],
            "needs": {
                "wheelchair": False,
                "elders": False,
                "kids": False,
            },
            "pinnedTableId": None,
            "closed": False,
        }
    )

    resolved = resolve_plan(problem, published)
    assignments = {
        assignment["memberId"]: assignment["tableId"]
        for assignment in resolved["assignments"]
    }
    published_assignments = {
        assignment["memberId"]: assignment["tableId"]
        for assignment in published["assignments"]
    }
    assert assignments.items() >= published_assignments.items()
    assert "g_000000000013" in assignments


def test_release_frees_one_guest_in_resolve_problem() -> None:
    problem = _load("problem-input-small.json")
    published = _load("plan-output.json")
    resolved = build_resolve_problem(
        problem,
        published,
        release=("g_000000000001",),
    )
    pinned = {
        pin["guestId"]: pin["tableId"]
        for pin in resolved["pinnedAssignments"]
    }
    assert "g_000000000001" not in pinned
    assert len(pinned) == 11


def test_s1_250_builds_all_pins() -> None:
    problem = _load("problem-input-250.json")
    published = {
        "assignments": [
            {"memberId": guest["id"], "tableId": "t_000001"}
            for guest in problem["guests"]
        ]
    }
    resolved = build_resolve_problem(problem, published)
    assert len(resolved["pinnedAssignments"]) == 250
    assert {
        pin["guestId"] for pin in resolved["pinnedAssignments"]
    } == {guest["id"] for guest in problem["guests"]}


def test_apply_move_happy_path_passes_plan_checker() -> None:
    problem = _load("problem-input-small.json")
    plan = _load("plan-output.json")
    moved, warnings = apply_move(
        plan,
        problem,
        "g_000000000012",
        "t_000002",
    )
    assert moved["basedOnRevision"] == plan["basedOnRevision"]
    assert warnings == []
    assert_plan_ok(problem, moved)


def test_apply_move_no_seat() -> None:
    problem = _load("problem-input-small.json")
    plan = _load("plan-output.json")
    with pytest.raises(NoSeatAvailable) as exc:
        apply_move(plan, problem, "g_000000000011", "t_000001")
    assert exc.value.code == "conflict"


def test_apply_move_unknown_guest_and_table() -> None:
    problem = _load("problem-input-small.json")
    plan = _load("plan-output.json")
    with pytest.raises(UnknownGuest) as guest_exc:
        apply_move(plan, problem, "g_000000000999", "t_000001")
    assert guest_exc.value.code == "validation_error"
    with pytest.raises(UnknownTable) as table_exc:
        apply_move(plan, problem, "g_000000000012", "t_999999")
    assert table_exc.value.code == "validation_error"


def test_apply_move_reports_each_warning() -> None:
    problem = _load("problem-input-small.json")
    plan = _load("plan-output.json")
    moved, warnings = apply_move(
        plan,
        problem,
        "g_000000000001",
        "t_000002",
    )
    assert moved["assignments"]
    assert any("Wheelchair" in warning for warning in warnings)
    assert any("Keep-apart" in warning for warning in warnings)
    assert any("buffer seat" in warning for warning in warnings)


def test_publish_refused_when_missing_or_stale() -> None:
    plan = _load("plan-output.json")
    with pytest.raises(PlanMissing) as missing_exc:
        check_publishable(None, 3)
    assert missing_exc.value.code == "not_found"
    with pytest.raises(PlanStale) as stale_exc:
        check_publishable(plan, 4)
    assert stale_exc.value.code == "revision_conflict"
    check_publishable(plan, 3)


def test_fake_plan_repo_round_trip() -> None:
    repo = FakePlanRepo()
    plan = _load("plan-output.json")
    repo.save_plan("e_000001", plan)
    repo.save_published_plan("e_000001", plan)
    plan["id"] = "changed"
    assert repo.get_latest_plan("e_000001")["id"] == "p_small01"
    assert repo.get_published_plan("e_000001")["id"] == "p_small01"
    assert repo.get_latest_plan("missing") is None
    assert repo.get_published_plan("missing") is None
