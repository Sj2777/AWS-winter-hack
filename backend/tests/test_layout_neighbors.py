"""RS-4b tests for the scale-independent table_neighbors rule."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from app.plans import cluster_solver
from app.plans.layout import table_neighbors as app_table_neighbors
from tests.support.plan_checker import (
    assert_plan_ok,
    table_neighbors as checker_table_neighbors,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
S1_DIR = REPO_ROOT / "backend" / "tests" / "fixtures" / "s1"
EDGE_DIR = Path(__file__).resolve().parent / "fixtures"

ALL_FIXTURES = [
    S1_DIR / "problem-input-small.json",
    S1_DIR / "problem-input-250.json",
    EDGE_DIR / "edge-oversized-cluster.json",
    EDGE_DIR / "edge-buffer-tight.json",
    EDGE_DIR / "edge-wheelchair-one-accessible.json",
    EDGE_DIR / "edge-pinned.json",
    EDGE_DIR / "edge-keepapart-conflict.json",
]


def _t(tid: str, x: float, y: float, neighbors: list[str] | None = None) -> dict:
    d: dict = {"id": tid, "label": tid.upper(), "seats": 10, "tags": [], "position": {"x": x, "y": y}}
    if neighbors is not None:
        d["neighbors"] = neighbors
    return d


@pytest.mark.parametrize("spacing", [0.05, 0.2, 0.5, 1.0])
def test_regular_grid_scale_independent(spacing: float) -> None:
    tables = [
        _t(f"t_{r}_{c}", c * spacing, r * spacing)
        for r in range(4)
        for c in range(4)
    ]
    nbrs = app_table_neighbors(tables)
    for tid, adj in nbrs.items():
        assert len(adj) >= 1, f"{tid} is isolated"
        for other in adj:
            assert tid in nbrs[other], "adjacency must be symmetric"
    for r in (1, 2):
        for c in (1, 2):
            assert len(nbrs[f"t_{r}_{c}"]) >= 2


def test_outlier_gets_only_nearest_neighbour() -> None:
    tables = [
        _t("t1", 0.1, 0.1),
        _t("t2", 0.2, 0.1),
        _t("t3", 0.1, 0.2),
        _t("t4", 0.2, 0.2),
        _t("t_far", 5.0, 0.2),  # nearest is t4
    ]
    nbrs = app_table_neighbors(tables)
    assert nbrs["t_far"] == {"t4"}
    assert "t_far" in nbrs["t4"]
    assert "t_far" not in nbrs["t1"]
    assert "t_far" not in nbrs["t2"]


def test_edge_cases_row_two_one_coincident_explicit() -> None:
    # Single row
    row = [_t(f"r{i}", i * 0.3, 0.5) for i in range(4)]
    rn = app_table_neighbors(row)
    assert rn["r0"] == {"r1"}
    assert rn["r1"] == {"r0", "r2"}
    assert rn["r2"] == {"r1", "r3"}
    assert rn["r3"] == {"r2"}

    # Two tables
    two = [_t("a", 0.0, 0.0), _t("b", 10.0, 10.0)]
    assert app_table_neighbors(two) == {"a": {"b"}, "b": {"a"}}

    # One table
    one = [_t("solo", 0.5, 0.5)]
    assert app_table_neighbors(one) == {"solo": set()}

    # Coincident tables
    coin = [_t("c1", 0.5, 0.5), _t("c2", 0.5, 0.5), _t("c3", 0.9, 0.5)]
    cn = app_table_neighbors(coin)
    assert "c2" in cn["c1"] and "c1" in cn["c2"]

    # Explicit neighbors override positions
    exp = [
        _t("x1", 0.0, 0.0, neighbors=["x3"]),
        _t("x2", 0.01, 0.0, neighbors=[]),
        _t("x3", 99.0, 99.0, neighbors=[]),
    ]
    en = app_table_neighbors(exp)
    assert en == {"x1": {"x3"}, "x2": set(), "x3": {"x1"}}


@pytest.mark.parametrize("path", ALL_FIXTURES, ids=lambda p: p.name)
def test_parity_on_all_fixtures(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert app_table_neighbors(data["tables"]) == checker_table_neighbors(data["tables"])


def test_parity_on_20_random_layouts() -> None:
    rng = random.Random(123)
    for trial in range(20):
        k = rng.randint(2, 20)
        tables = [_t(f"t{i}", rng.random() * 5, rng.random() * 5) for i in range(k)]
        app_n = app_table_neighbors(tables)
        chk_n = checker_table_neighbors(tables)
        assert app_n == chk_n, f"parity mismatch on trial {trial}"


def test_250_fixture_adjacent_split_without_fallback_note() -> None:
    data = json.loads((S1_DIR / "problem-input-250.json").read_text(encoding="utf-8"))
    nbrs = app_table_neighbors(data["tables"])
    assert all(len(adj) >= 1 for adj in nbrs.values())

    plan = cluster_solver.solve_problem(data, seed=1, workers=1)
    assert_plan_ok(data, plan)
    assert plan["unseated"] == []
    assert plan["stats"]["clusterSplits"] == ["c_000000000001"]
    assert "split_not_adjacent" not in plan["stats"]["notes"]
