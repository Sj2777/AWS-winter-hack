"""RS-5 tests for the pure cluster ProblemInput builder."""

from __future__ import annotations

import copy
import json
import random

import pytest

from app.domain.models import ProblemInput
from app.domain.services.problem_builder import (
    ProblemBuildError,
    build_problem_input,
    validate_problem_input,
)
from app.plans import cluster_solver
from tests.support.plan_checker import assert_plan_ok

def _event(
    *,
    buffer_seats: int | None = 2,
    tables: list[dict] | None = None,
    constraints: list[dict] | None = None,
) -> dict:
    settings: dict = {}
    if buffer_seats is not None:
        settings["bufferSeats"] = buffer_seats
    return {
        "id": "e_000001",
        "revision": 4,
        "settings": settings,
        "tables": tables
        if tables is not None
        else [
            {"id": "t_000001", "label": "T1", "seats": 10, "tags": ["accessible", "warm"], "position": {"x": 0.2, "y": 0.5}},
            {"id": "t_000002", "label": "T2", "seats": 10, "tags": ["kids"], "position": {"x": 0.5, "y": 0.5}},
        ],
        "constraints": constraints if constraints is not None else [],
    }


def _guest(
    gid: str,
    *,
    status: str = "invited",
    age: int = 32,
    cluster_id: str | None = None,
    wheelchair: bool = False,
    family_side: str | None = "bride",
    vip_tier: int = 0,
    extra: dict | None = None,
) -> dict:
    g: dict = {
        "id": gid,
        "name": f"Guest {gid}",
        "age": age,
        "source": "csv",
        "status": status,
        "familySide": family_side,
        "vipTier": vip_tier,
        "wheelchair": wheelchair,
        "clusterId": cluster_id,
        "phone": "9999999999",
        "pinHash": "secret_hash",
        "pinSalt": "secret_salt",
        "note": "private note",
        "wantsToSitWith": ["g_000000000001"],
    }
    if extra:
        g.update(extra)
    return g


def _cluster(
    cid: str,
    *,
    wheelchair: bool = False,
    elders: bool = False,
    kids: bool = False,
    pinned_table_id: str | None = None,
    closed: bool = False,
) -> dict:
    return {
        "id": cid,
        "name": f"Cluster {cid}",
        "ownerId": "g_000000000001",
        "needs": {"wheelchair": wheelchair, "elders": elders, "kids": kids},
        "closed": closed,
        "pinnedTableId": pinned_table_id,
        "version": 1,
    }


def test_statuses_and_unknown_status_raises() -> None:
    ev = _event()
    guests = [
        _guest("g_000000000001", status="invited"),
        _guest("g_000000000002", status="approved"),
        _guest("g_000000000003", status="pending"),
        _guest("g_000000000004", status="rejected"),
    ]
    res = build_problem_input(ev, guests, [])
    ProblemInput.model_validate(res.problem)

    by_id = {g["id"]: g for g in res.problem["guests"]}
    assert set(by_id) == {"g_000000000001", "g_000000000002", "g_000000000003"}
    assert by_id["g_000000000001"]["priority"] == "normal"
    assert by_id["g_000000000002"]["priority"] == "normal"
    assert by_id["g_000000000003"]["priority"] == "low"

    with pytest.raises(ProblemBuildError):
        build_problem_input(ev, [_guest("g_000000000096", status="mystery")], [])


def test_private_fields_never_appear_in_output() -> None:
    res = build_problem_input(_event(), [_guest("g_000000000001")], [])
    dumped = json.dumps(res.problem)
    for forbidden in ("phone", "pinHash", "pinSalt", "note", "wantsToSitWith", "9999999999", "secret_hash"):
        assert forbidden not in dumped


def test_singletons_grouping_and_effective_needs() -> None:
    ev = _event()
    guests = [
        _guest("g_000000000001", cluster_id="c_000000000101"),
        _guest("g_000000000002", cluster_id="c_000000000102", wheelchair=True),
        _guest("g_000000000003", cluster_id="c_000000000102"),
        _guest("g_000000000004", cluster_id=None, wheelchair=True),
    ]
    clusters = [
        _cluster("c_000000000101", wheelchair=True, elders=True),
        _cluster("c_000000000102", wheelchair=False, kids=True),
    ]
    res = build_problem_input(ev, guests, clusters)
    ProblemInput.model_validate(res.problem)

    c_by_id = {c["id"]: c for c in res.problem["clusters"]}
    assert c_by_id["c_000000000101"]["needs"] == {"wheelchair": True, "elders": True, "kids": False}
    assert c_by_id["c_000000000102"]["needs"] == {"wheelchair": True, "elders": False, "kids": True}
    assert c_by_id["c_000000000102"]["memberIds"] == ["g_000000000002", "g_000000000003"]
    assert c_by_id["s_g_000000000004"]["needs"] == {"wheelchair": True, "elders": False, "kids": False}


def test_dangling_cluster_and_empty_cluster_dropped() -> None:
    ev = _event()
    guests = [
        _guest("g_000000000001", cluster_id="c_000000000103"),
        _guest("g_000000000002", status="rejected", cluster_id="c_000000000104"),
    ]
    clusters = [_cluster("c_000000000104")]
    res = build_problem_input(ev, guests, clusters)
    codes = {w["code"] for w in res.warnings}
    assert "dangling_cluster" in codes
    assert "empty_cluster_dropped" in codes
    assert [c["id"] for c in res.problem["clusters"]] == ["s_g_000000000001"]


def test_buffer_default_and_exceeds_seats_warning() -> None:
    res_def = build_problem_input(_event(buffer_seats=None), [_guest("g_000000000001")], [])
    assert res_def.problem["settings"]["bufferSeats"] == 0
    assert res_def.problem["settings"]["seniorAge"] == 60

    res_big = build_problem_input(_event(buffer_seats=99), [_guest("g_000000000001")], [])
    assert res_big.problem["settings"]["bufferSeats"] == 99
    assert any(w["code"] == "buffer_exceeds_seats" for w in res_big.warnings)


def test_constraints_mapping_and_dropping() -> None:
    ev = _event(
        constraints=[
            {"id": "c_000001", "type": "keep_apart", "memberIds": ["g_000000000001", "g_000000000002"]},
            {"id": "c_000002", "type": "feud", "memberIds": ["g_000000000001", "g_000000000003"]},
            {"id": "c_000003", "type": "dispute", "memberIds": ["g_000000000002", "g_000000000003"]},
            {"id": "c_000004", "type": "keep_apart", "memberIds": ["g_000000000001", "g_000000000099"]},
            {"id": "c_000005", "type": "keep_apart", "memberIds": ["g_000000000001", "g_000000000001"]},
        ]
    )
    guests = [_guest("g_000000000001"), _guest("g_000000000002"), _guest("g_000000000003"), _guest("g_000000000099", status="rejected")]
    res = build_problem_input(ev, guests, [])
    ProblemInput.model_validate(res.problem)
    by_id = {c["id"]: c for c in res.problem["constraints"]}
    assert set(by_id) == {"c_000001", "c_000002", "c_000003"}
    assert by_id["c_000003"]["type"] == "feud"
    codes = {w["code"] for w in res.warnings}
    assert "legacy_constraint_type" in codes
    assert "constraint_dropped" in codes


def test_pins_filtering_and_default_empty() -> None:
    guests = [_guest("g_000000000001"), _guest("g_000000000099", status="rejected")]
    res_none = build_problem_input(_event(), guests, [])
    assert res_none.problem["pinnedAssignments"] == []

    res = build_problem_input(
        _event(),
        guests,
        [],
        pinned_assignments=[
            {"guestId": "g_000000000001", "tableId": "t_999999"},  # unknown table kept for solver
            {"guestId": "g_000000000099", "tableId": "t_000001"},  # excluded guest dropped
            {"guestId": "g_000000000098", "tableId": "t_000001"},  # unknown guest dropped
        ],
    )
    assert res.problem["pinnedAssignments"] == [{"guestId": "g_000000000001", "tableId": "t_999999"}]
    assert any(w["code"] == "pin_dropped_unknown_guest" for w in res.warnings)


def test_table_positions_generated_and_order_preserved() -> None:
    tables_no_pos = [
        {"id": "t_000001", "label": "B", "seats": 8, "tags": []},
        {"id": "t_000002", "label": "A", "seats": 8, "tags": [], "position": {"x": 0.2, "y": 0.3}},
    ]
    res = build_problem_input(_event(tables=tables_no_pos), [_guest("g_000000000001")], [])
    ProblemInput.model_validate(res.problem)
    assert [t["id"] for t in res.problem["tables"]] == ["t_000001", "t_000002"]
    assert all("position" in t and "x" in t["position"] for t in res.problem["tables"])
    assert any(w["code"] == "table_positions_generated" for w in res.warnings)


def test_determinism_under_shuffled_inputs() -> None:
    guests = [_guest(f"g_{i:012d}", cluster_id=f"c_{(i % 3):012d}" if i < 9 else None) for i in range(12)]
    clusters = [_cluster(f"c_{i:012d}") for i in range(3)]
    ev = _event()

    r1 = build_problem_input(ev, guests, clusters)
    rng = random.Random(42)
    g2 = list(guests)
    c2 = list(clusters)
    rng.shuffle(g2)
    rng.shuffle(c2)
    r2 = build_problem_input(ev, g2, c2)
    assert r1.problem == r2.problem


def test_end_to_end_build_and_solve_30_guests() -> None:
    tables = [
        {"id": f"t_{i:06d}", "label": f"T{i}", "seats": 8, "tags": ["accessible", "warm"] if i == 1 else [], "position": {"x": 0.2 * i, "y": 0.5}}
        for i in range(1, 5)
    ]  # 32 total seats, buffer=2 -> 30 normal
    guests = [
        _guest(f"g_{i:012d}", status="invited", cluster_id=f"c_{((i // 4) + 1):012d}" if i <= 16 else None, wheelchair=(i == 1))
        for i in range(1, 29)
    ]
    guests.append(_guest("g_000000000029", status="pending"))
    guests.append(_guest("g_000000000030", status="rejected"))
    clusters = [_cluster(f"c_{i:012d}") for i in range(1, 6)]

    res = build_problem_input(_event(buffer_seats=2, tables=tables), guests, clusters)
    ProblemInput.model_validate(res.problem)
    plan = cluster_solver.solve_problem(res.problem, seed=1, workers=1)
    assert_plan_ok(res.problem, plan)
    all_ids = {a["memberId"] for a in plan["assignments"]} | set(plan["unseated"])
    assert "g_000000000030" not in all_ids
    assert "g_000000000029" in {a["memberId"] for a in plan["assignments"]}


def test_validate_problem_input_catches_bad_structures() -> None:
    base = build_problem_input(_event(), [_guest("g_000000000001"), _guest("g_000000000002")], []).problem

    # Guest in two clusters
    dup = copy.deepcopy(base)
    dup["clusters"][0]["memberIds"].append("g_000000000002")
    with pytest.raises(ProblemBuildError, match="2 clusters"):
        validate_problem_input(dup)

    # Guest in zero clusters
    missing = copy.deepcopy(base)
    missing["clusters"] = [missing["clusters"][0]]
    with pytest.raises(ProblemBuildError, match="0 clusters"):
        validate_problem_input(missing)

    # Unknown member
    unk = copy.deepcopy(base)
    unk["clusters"][0]["memberIds"].append("g_000000000097")
    with pytest.raises(ProblemBuildError, match="unknown guest"):
        validate_problem_input(unk)
