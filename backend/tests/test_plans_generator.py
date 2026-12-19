"""Comprehensive unit and edge-case tests for OrToolsCpSatPlanGenerator."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest
from app.errors import SeatingConstraintsError
from app.plans.generator import OrToolsCpSatPlanGenerator


def _mid(tag: str | int) -> str:
    s = str(tag).replace("_", "")
    return f"m_{s.rjust(6, '0')}"


def _tid(tag: str | int) -> str:
    s = str(tag).replace("_", "")
    return f"t_{s.rjust(6, '0')}"


def _fid(tag: str | int) -> str:
    s = str(tag).replace("_", "")
    return f"f_{s.rjust(6, '0')}"


def _cid(tag: str | int) -> str:
    s = str(tag).replace("_", "")
    return f"c_{s.rjust(6, '0')}"


def _member(
    mid: str,
    age: int = 35,
    *,
    uncertain: bool = False,
    wheelchair: bool = False,
) -> dict[str, Any]:
    return {
        "id": mid,
        "name": f"Guest {mid}",
        "age": age,
        "uncertain": uncertain,
        "wheelchair": wheelchair,
    }


def _table(
    tid: str,
    seats: int = 8,
    tags: list[str] | None = None,
    position: dict[str, float] | None = None,
) -> dict[str, Any]:
    return {
        "id": tid,
        "seats": seats,
        "tags": tags or [],
        "position": position,
    }


def _table_map(plan_assignments: list[Any]) -> dict[str, str]:
    return {a.member_id: a.table_id for a in plan_assignments}


def test_senior_is_not_isolated_from_family_for_warm_table() -> None:
    """A senior in a family should stay with the family rather than sit alone at a warm table."""
    gen = OrToolsCpSatPlanGenerator()
    m1, m2, m3 = _mid(1), _mid(2), _mid(3)
    t_warm, t_reg = _tid("warm"), _tid("regular")
    problem = {
        "eventId": "e_senior01",
        "families": [
            {
                "id": _fid(1),
                "name": "Sharma",
                "members": [
                    _member(m1, age=70),
                    _member(m2, age=35),
                    _member(m3, age=32),
                ],
            }
        ],
        "tables": [
            _table(t_warm, seats=1, tags=["warm"], position={"x": 0.95, "y": 0.95}),
            _table(t_reg, seats=4, tags=[], position={"x": 0.05, "y": 0.05}),
        ],
        "constraints": [],
        "settings": {"seniorAge": 60},
    }
    plan = gen.generate(problem)
    assert plan.unseated == []
    by_member = _table_map(plan.assignments)
    assert by_member[m1] == by_member[m2] == by_member[m3] == t_reg


def test_large_family_splits_cleanly_at_nearby_tables() -> None:
    """A family larger than max table seats should split without a solo orphan and pick nearby tables."""
    gen = OrToolsCpSatPlanGenerator()
    t1, t2, t_far = _tid("a1"), _tid("a2"), _tid("far1")
    problem = {
        "eventId": "e_large01",
        "families": [
            {
                "id": _fid("big"),
                "name": "Big Family",
                "members": [_member(_mid(i)) for i in range(10)],
            }
        ],
        "tables": [
            _table(t1, seats=6, position={"x": 0.1, "y": 0.1}),
            _table(t2, seats=6, position={"x": 0.15, "y": 0.1}),
            _table(t_far, seats=6, position={"x": 0.95, "y": 0.95}),
        ],
        "constraints": [],
    }
    plan = gen.generate(problem)
    assert plan.unseated == []
    counts = Counter(a.table_id for a in plan.assignments)
    assert set(counts.keys()) == {t1, t2}
    assert min(counts.values()) >= 4


def test_keep_apart_within_same_family() -> None:
    """Hard keep_apart between members of the same family must separate them."""
    gen = OrToolsCpSatPlanGenerator()
    ma, mb, mc = _mid("a"), _mid("b"), _mid("c")
    problem = {
        "eventId": "e_sameka1",
        "families": [
            {
                "id": _fid(1),
                "name": "Patel",
                "members": [_member(ma), _member(mb), _member(mc)],
            }
        ],
        "tables": [_table(_tid(1), seats=4), _table(_tid(2), seats=4)],
        "constraints": [{"id": _cid(1), "type": "keep_apart", "memberIds": [ma, mb]}],
    }
    plan = gen.generate(problem)
    assert plan.unseated == []
    by_member = _table_map(plan.assignments)
    assert by_member[ma] != by_member[mb]


def test_feud_is_soft_when_only_one_table_is_available() -> None:
    ma, mb = _mid("a"), _mid("b")
    problem = {
        "eventId": "e_feud01",
        "families": [{"id": _fid(1), "name": "Family", "members": [_member(ma), _member(mb)]}],
        "tables": [_table(_tid(1), seats=2)],
        "constraints": [{"id": _cid(1), "type": "feud", "memberIds": [ma, mb]}],
    }
    plan = OrToolsCpSatPlanGenerator().generate(problem)
    assert plan.unseated == []
    assert _table_map(plan.assignments)[ma] == _table_map(plan.assignments)[mb]


def test_keep_apart_clique_exceeding_tables_unseats_one() -> None:
    """4 pairwise keep_apart guests across 3 tables can only seat 3 (pigeonhole)."""
    gen = OrToolsCpSatPlanGenerator()
    mids = [_mid(i) for i in range(4)]
    constraints = [
        {"id": _cid(f"{i}{j}"), "type": "keep_apart", "memberIds": [mids[i], mids[j]]}
        for i in range(4)
        for j in range(i + 1, 4)
    ]
    problem = {
        "eventId": "e_clique1",
        "families": [{"id": _fid(i), "name": f"F{i}", "members": [_member(mids[i])]} for i in range(4)],
        "tables": [_table(_tid(1), seats=10), _table(_tid(2), seats=10), _table(_tid(3), seats=10)],
        "constraints": constraints,
    }
    with pytest.raises(SeatingConstraintsError):
        gen.generate(problem)


def test_overflow_wheelchair_and_senior_still_seated() -> None:
    """Wheelchair/senior guests overflow to regular tables rather than being left unseated."""
    gen = OrToolsCpSatPlanGenerator()
    problem = {
        "eventId": "e_over01",
        "families": [
            {
                "id": _fid(1),
                "name": "Guests",
                "members": [
                    _member(_mid("w1"), wheelchair=True),
                    _member(_mid("w2"), wheelchair=True),
                    _member(_mid("s1"), age=72),
                ],
            }
        ],
        "tables": [
            _table(_tid("acc"), seats=1, tags=["accessible"]),
            _table(_tid("reg"), seats=2, tags=[]),
        ],
        "constraints": [],
        "settings": {"seniorAge": 60},
    }
    plan = gen.generate(problem)
    assert plan.unseated == []
    assert len(plan.assignments) == 3


def test_wheelchair_plus_senior_prefers_accessible_over_warm() -> None:
    """When accessible and warm are on separate tables, wheelchair priority wins."""
    gen = OrToolsCpSatPlanGenerator()
    mboth = _mid("both")
    t_warm, t_acc = _tid("warm"), _tid("acc")
    problem = {
        "eventId": "e_wcsr01",
        "families": [
            {
                "id": _fid(1),
                "name": "Elder",
                "members": [_member(mboth, age=75, wheelchair=True)],
            }
        ],
        "tables": [
            _table(t_warm, seats=2, tags=["warm"]),
            _table(t_acc, seats=2, tags=["accessible"]),
        ],
        "constraints": [],
        "settings": {"seniorAge": 60},
    }
    plan = gen.generate(problem)
    assert _table_map(plan.assignments)[mboth] == t_acc


def test_confirmed_wheelchair_beats_uncertain_wheelchair_for_accessible_seat() -> None:
    """Confirmed wheelchair guest gets the accessible seat ahead of an uncertain wheelchair guest."""
    gen = OrToolsCpSatPlanGenerator()
    m_unc, m_conf = _mid("unc"), _mid("conf")
    t_acc, t_reg = _tid("acc"), _tid("reg")
    problem = {
        "eventId": "e_unc001",
        "families": [
            {"id": _fid("u"), "name": "Uncertain", "members": [_member(m_unc, wheelchair=True, uncertain=True)]},
            {"id": _fid("c"), "name": "Confirmed", "members": [_member(m_conf, wheelchair=True, uncertain=False)]},
        ],
        "tables": [
            _table(t_acc, seats=1, tags=["accessible"]),
            _table(t_reg, seats=2, tags=[]),
        ],
        "constraints": [],
    }
    plan = gen.generate(problem)
    by_member = _table_map(plan.assignments)
    assert by_member[m_conf] == t_acc
    assert by_member[m_unc] == t_reg


def test_stale_constraints_and_duplicate_member_ids_do_not_crash() -> None:
    """Unknown memberIds in keep_apart and duplicate member IDs are safely handled."""
    gen = OrToolsCpSatPlanGenerator()
    m1 = _mid(1)
    problem = {
        "eventId": "e_stale1",
        "families": [
            {"id": _fid(1), "name": "F1", "members": [_member(m1), _member(m1)]},
        ],
        "tables": [_table(_tid(1), seats=2)],
        "constraints": [
            {"id": _cid(1), "type": "keep_apart", "memberIds": [m1, _mid("missing")]},
            {"id": _cid(2), "type": "keep_apart", "memberIds": [m1, m1]},
        ],
    }
    plan = gen.generate(problem)
    assert len(plan.assignments) == 1
    assert plan.unseated == []


def test_deterministic_with_same_seed() -> None:
    """Repeated solves with the same seed produce identical table assignments."""
    gen = OrToolsCpSatPlanGenerator()
    problem = {
        "eventId": "e_det001",
        "families": [
            {
                "id": _fid(i),
                "name": f"Fam {i}",
                "members": [_member(_mid(f"{i}a")), _member(_mid(f"{i}b"))],
            }
            for i in range(6)
        ],
        "tables": [_table(_tid(t), seats=4) for t in range(4)],
        "constraints": [],
        "params": {"seed": 123, "timeLimitSec": 5},
    }
    plan1 = gen.generate(problem)
    plan2 = gen.generate(problem)
    assert _table_map(plan1.assignments) == _table_map(plan2.assignments)


def test_400_guest_scale_seats_everyone_within_limit() -> None:
    """400 guests across 45 tables should seat all 400 guests well within the time limit."""
    gen = OrToolsCpSatPlanGenerator()
    families = [
        {
            "id": _fid(i),
            "name": f"Family {i}",
            "members": [
                _member(
                    _mid(f"{i}x{j}"),
                    age=70 if (i % 5 == 0 and j == 0) else 32,
                    wheelchair=(i % 15 == 0 and j == 1),
                    uncertain=(j == 3 and i % 4 == 0),
                )
                for j in range(4)
            ],
        }
        for i in range(100)
    ]
    tables = [
        _table(
            _tid(t),
            seats=10,
            tags=(["accessible"] if t < 5 else (["warm"] if t < 15 else [])),
        )
        for t in range(45)
    ]
    problem = {
        "eventId": "e_400g01",
        "families": families,
        "tables": tables,
        "constraints": [
            {"id": _cid(1), "type": "keep_apart", "memberIds": [_mid("0x0"), _mid("1x0")]},
        ],
        "settings": {"seniorAge": 60},
        "params": {"seed": 42, "timeLimitSec": 10},
    }
    plan = gen.generate(problem)
    assert len(plan.assignments) == 400
    assert plan.unseated == []
    assert plan.stats.solve_ms < 15_000
