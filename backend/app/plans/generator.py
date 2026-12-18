"""PlanGenerator protocol, Phase 1 stub, and Google OR-Tools CP-SAT solver."""

from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass
from typing import Any, Protocol

from ortools.sat.python import cp_model

from app.domain.models import Plan, PlanAssignment, PlanStats
from app.errors import PlanGenerationUnavailableError


class PlanGenerator(Protocol):
    """Solver interface for generating seating plans from a problem dict."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        """Generate a seating plan from a problem-builder dict."""
        ...


class NotAvailableGenerator:
    """Phase 1 PlanGenerator stub that raises 501 plan_generation_unavailable."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        raise PlanGenerationUnavailableError()


@dataclass(frozen=True)
class _SolverGuest:
    member_id: str
    family_idx: int
    age: int
    uncertain: bool
    wheelchair: bool


@dataclass(frozen=True)
class _SolverTable:
    table_id: str
    seats: int
    tags: frozenset[str]


_DEFAULT_TIME_LIMIT_SEC = 15.0
_MAX_TIME_LIMIT_SEC = 20.0


def _resolve_time_limit_sec(params: dict[str, Any]) -> float:
    """Resolve solver time limit from SOLVER_TIME_LIMIT_SEC env var (default 15s, max 20s)."""
    env_raw = os.environ.get("SOLVER_TIME_LIMIT_SEC")
    env_limit = _DEFAULT_TIME_LIMIT_SEC
    if env_raw:
        try:
            env_limit = float(env_raw)
        except ValueError:
            env_limit = _DEFAULT_TIME_LIMIT_SEC
    env_limit = min(max(1.0, env_limit), _MAX_TIME_LIMIT_SEC)
    requested = params.get("timeLimitSec")
    if requested is not None:
        return min(max(1.0, float(requested)), env_limit)
    return env_limit


class OrToolsCpSatPlanGenerator:
    """Google OR-Tools CP-SAT seating solver adapting ProblemInput to Plan."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        started = time.perf_counter()

        event_id = str(problem.get("eventId") or "e_000000")
        based_on_revision = int(problem.get("revision") or 0)
        version = int(problem.get("version") or 1)
        settings = problem.get("settings") or {}
        params = problem.get("params") or {}
        senior_age = int(settings.get("seniorAge") or 60)
        time_limit_sec = _resolve_time_limit_sec(params)
        seed = int(params.get("seed") or 42)

        # Adapt families/members -> solver guests
        guests: list[_SolverGuest] = []
        family_member_indices: list[list[int]] = []
        member_idx_by_id: dict[str, int] = {}

        for fam_idx, fam in enumerate(problem.get("families") or []):
            members_in_fam: list[int] = []
            for m in fam.get("members") or []:
                g_idx = len(guests)
                member_id = str(m["id"])
                guests.append(
                    _SolverGuest(
                        member_id=member_id,
                        family_idx=fam_idx,
                        age=int(m.get("age", 30)),
                        uncertain=bool(m.get("uncertain", False)),
                        wheelchair=bool(m.get("wheelchair", False)),
                    )
                )
                member_idx_by_id[member_id] = g_idx
                members_in_fam.append(g_idx)
            if members_in_fam:
                family_member_indices.append(members_in_fam)

        # Adapt tables -> solver tables with seat capacity
        tables: list[_SolverTable] = [
            _SolverTable(
                table_id=str(t["id"]),
                seats=int(t.get("seats", 8)),
                tags=frozenset(t.get("tags") or []),
            )
            for t in (problem.get("tables") or [])
        ]

        if not guests or not tables:
            unseated = [g.member_id for g in guests]
            solve_ms = max(1, int((time.perf_counter() - started) * 1000))
            return Plan(
                id=f"p_{secrets.token_hex(4)}",
                eventId=event_id,
                version=version,
                basedOnRevision=based_on_revision,
                stale=False,
                assignments=[],
                unseated=unseated,
                stats=PlanStats(
                    status="infeasible" if unseated else "optimal",
                    objective=float(len(unseated) * 10000),
                    solveMs=solve_ms,
                    notes=(
                        "No tables available for guests."
                        if unseated
                        else "No guests to seat."
                    ),
                ),
            )

        model = cp_model.CpModel()
        num_guests = len(guests)
        num_tables = len(tables)

        x = [
            [model.new_bool_var(f"x_{g}_{t}") for t in range(num_tables)]
            for g in range(num_guests)
        ]
        unseated_vars = [model.new_bool_var(f"u_{g}") for g in range(num_guests)]

        # 1. Each guest is seated at exactly one table or marked unseated
        for g in range(num_guests):
            model.add(sum(x[g][t] for t in range(num_tables)) + unseated_vars[g] == 1)

        # 2. Table seat capacity
        for t in range(num_tables):
            model.add(sum(x[g][t] for g in range(num_guests)) <= tables[t].seats)

        # 3. Hard keep_apart constraints
        for c in problem.get("constraints") or []:
            if c.get("type") == "keep_apart":
                pair = c.get("memberIds") or []
                if len(pair) == 2:
                    a_id, b_id = str(pair[0]), str(pair[1])
                    if a_id in member_idx_by_id and b_id in member_idx_by_id:
                        ga = member_idx_by_id[a_id]
                        gb = member_idx_by_id[b_id]
                        for t in range(num_tables):
                            model.add(x[ga][t] + x[gb][t] <= 1)

        # 4. Objective: minimize unseated guests, accessibility/warmth mismatches, and family splits
        objective_terms: list[cp_model.LinearExpr] = []
        for g, guest in enumerate(guests):
            objective_terms.append(10_000 * unseated_vars[g])
            for t, table in enumerate(tables):
                if guest.wheelchair and "accessible" not in table.tags:
                    objective_terms.append(500 * x[g][t])
                if guest.age >= senior_age and "warm" not in table.tags:
                    objective_terms.append(100 * x[g][t])

        for fam_members in family_member_indices:
            if len(fam_members) > 1:
                for t in range(num_tables):
                    fam_at_t = model.new_bool_var(f"fam_{fam_members[0]}_{t}")
                    for g in fam_members:
                        model.add(x[g][t] <= fam_at_t)
                    objective_terms.append(50 * fam_at_t)

        model.minimize(sum(objective_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(1.0, time_limit_sec)
        solver.parameters.random_seed = seed
        solve_status = solver.solve(model)

        assignments: list[PlanAssignment] = []
        unseated: list[str] = []

        if solve_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for g, guest in enumerate(guests):
                if solver.value(unseated_vars[g]) == 1:
                    unseated.append(guest.member_id)
                else:
                    for t, table in enumerate(tables):
                        if solver.value(x[g][t]) == 1:
                            assignments.append(
                                PlanAssignment(
                                    memberId=guest.member_id,
                                    tableId=table.table_id,
                                    tentative=guest.uncertain,
                                )
                            )
                            break
            status_str = (
                "infeasible"
                if unseated
                else ("optimal" if solve_status == cp_model.OPTIMAL else "feasible")
            )
            objective_val = round(float(solver.objective_value), 2)
        else:
            unseated = [g.member_id for g in guests]
            status_str = "infeasible"
            objective_val = float(len(guests) * 10_000)

        solve_ms = max(1, int((time.perf_counter() - started) * 1000))
        notes = (
            f"CP-SAT ({status_str}): seated {len(assignments)} guest(s) across {num_tables} table(s)."
            + (
                " Stopped at time limit with best feasible plan."
                if solve_status == cp_model.FEASIBLE
                else ""
            )
            + (f" {len(unseated)} unseated." if unseated else "")
        )

        return Plan(
            id=f"p_{secrets.token_hex(4)}",
            eventId=event_id,
            version=version,
            basedOnRevision=based_on_revision,
            stale=False,
            assignments=assignments,
            unseated=unseated,
            stats=PlanStats(
                status=status_str,
                objective=objective_val,
                solveMs=solve_ms,
                notes=notes,
            ),
        )
