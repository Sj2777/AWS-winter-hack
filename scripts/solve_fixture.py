"""CLI to validate and solve a redesign ProblemInput fixture locally.

Usage:
    python scripts/solve_fixture.py <fixture.json> [--solver naive|current] [--seed N] [--json]

Exit codes:
    0: plan passed check_plan
    1: plan failed check_plan
    2: load / validation / solver error
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Isolated import of the temporary mirror model from RS-0.
# Replace this single line with the real ProblemInput import when Step 0 stubs land.
from tests.test_problem_input_fixtures import _RedesignProblemInput as ProblemInputModel  # noqa: E402
from tests.support.naive_solver import solve_naive  # noqa: E402
from tests.support.plan_checker import check_plan  # noqa: E402


def solve_with_current_generator(problem: dict[str, Any], *, seed: int = 1) -> dict[str, Any]:
    """Adapter for ``app.plans.generator.OrToolsCpSatPlanGenerator``."""
    from app.plans.generator import OrToolsCpSatPlanGenerator

    prob = dict(problem)
    params = dict(prob.get("params") or {})
    params["seed"] = seed
    prob["params"] = params
    return OrToolsCpSatPlanGenerator().generate(prob)  # type: ignore[return-value]


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Solve and check a ProblemInput fixture.")
    parser.add_argument("fixture", help="Path to ProblemInput JSON fixture.")
    parser.add_argument(
        "--solver",
        choices=("naive", "cluster", "current"),
        default="naive",
        help="Solver to run (default: naive).",
    )
    parser.add_argument("--seed", type=int, default=None, help="Override params.seed.")
    parser.add_argument("--json", action="store_true", help="Print JSON summary.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    fixture_path = Path(args.fixture)
    if not fixture_path.is_file():
        print(f"ERROR: fixture not found: {fixture_path}", file=sys.stderr)
        return 2

    try:
        raw = json.loads(fixture_path.read_text(encoding="utf-8"))
        validated = ProblemInputModel.model_validate(raw)
        problem = validated.model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to load/validate fixture: {exc}", file=sys.stderr)
        return 2

    seed = args.seed if args.seed is not None else int(problem["params"]["seed"])

    t0 = time.perf_counter()
    try:
        if args.solver == "naive":
            plan = solve_naive(problem, seed=seed)
        elif args.solver == "cluster":
            from app.plans.cluster_solver import solve_problem

            plan = solve_problem(problem, seed=seed)
        else:
            plan = solve_with_current_generator(problem, seed=seed)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: solver failed: {exc}", file=sys.stderr)
        return 2
    elapsed_sec = time.perf_counter() - t0

    result = check_plan(problem, plan)
    stats = plan.get("stats") or {}
    splits = list(stats.get("clusterSplits") or [])
    seated_count = len(plan.get("assignments") or [])
    unseated_count = len(plan.get("unseated") or [])
    solver_used = stats.get("solver", args.solver)
    solve_status = stats.get("status", "unknown")

    if args.json:
        out = {
            "fixture": fixture_path.name,
            "solver": solver_used,
            "status": solve_status,
            "objective": stats.get("objective"),
            "seed": seed,
            "guests": len(problem["guests"]),
            "clusters": len(problem["clusters"]),
            "tables": len(problem["tables"]),
            "seated": seated_count,
            "unseated": unseated_count,
            "clusterSplits": splits,
            "solveTimeSec": round(elapsed_sec, 4),
            "ok": result.ok,
            "notes": stats.get("notes", ""),
            "violations": [
                {"code": v.code, "message": v.message, "ids": list(v.ids)}
                for v in result.violations
            ],
            "softNotes": result.soft_notes,
        }
        print(json.dumps(out, indent=2))
    else:
        print(f"Fixture:  {fixture_path.name}")
        print(f"Solver:   {solver_used} (status={solve_status}, seed={seed})")
        print(f"Size:     {len(problem['guests'])} guests, {len(problem['clusters'])} clusters, {len(problem['tables'])} tables")
        print(f"Result:   {seated_count} seated, {unseated_count} unseated")
        print(f"Splits:   {splits if splits else 'none'}")
        print(f"Time:     {elapsed_sec:.4f}s")
        if stats.get("notes"):
            print(f"Notes:    {stats['notes']}")
        print(str(result))

    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

