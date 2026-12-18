"""PlanGenerator protocol, Phase 1 stub, and Google OR-Tools CP-SAT solver."""

from __future__ import annotations

import math
import os
import secrets
import time
from collections import defaultdict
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
    position: tuple[float, float] | None


_DEFAULT_TIME_LIMIT_SEC = 15.0
_MAX_TIME_LIMIT_SEC = 20.0

# Objective weights (lower is better)
_UNSEATED_PENALTY = 10_000
_WHEELCHAIR_CONFIRMED_PENALTY = 500
_WHEELCHAIR_UNCERTAIN_PENALTY = 350
_FAMILY_TABLE_SPLIT_PENALTY = 150
_FAMILY_SINGLETON_PENALTY = 120
_SENIOR_CONFIRMED_PENALTY = 100
_SENIOR_UNCERTAIN_PENALTY = 60
_TABLE_USED_PENALTY = 5
_PROXIMITY_WEIGHT = 40
_MAX_TABLES_FOR_PAIRWISE_PROXIMITY = 45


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


def _parse_position(raw: Any) -> tuple[float, float] | None:
    if not isinstance(raw, dict):
        return None
    x_val = raw.get("x")
    y_val = raw.get("y")
    if isinstance(x_val, (int, float)) and isinstance(y_val, (int, float)):
        return (float(x_val), float(y_val))
    return None


def _table_distance(a: _SolverTable, b: _SolverTable) -> float:
    if a.position is None or b.position is None:
        return 0.0
    return math.hypot(a.position[0] - b.position[0], a.position[1] - b.position[1])


def _greedy_warm_start(
    guests: list[_SolverGuest],
    tables: list[_SolverTable],
    family_member_indices: list[list[int]],
    keep_apart_adj: dict[int, set[int]],
    senior_age: int,
) -> tuple[dict[int, int], set[int]]:
    """Build a fast feasible greedy assignment respecting keep_apart and table capacity."""
    remaining_seats = [t.seats for t in tables]
    table_occupants: list[set[int]] = [set() for _ in tables]
    assigned: dict[int, int] = {}
    unseated: set[int] = set()

    def _can_sit(g_idx: int, t_idx: int) -> bool:
        if remaining_seats[t_idx] <= 0:
            return False
        blocked = keep_apart_adj.get(g_idx)
        if blocked and not blocked.isdisjoint(table_occupants[t_idx]):
            return False
        return True

    def _guest_penalty(guest: _SolverGuest, table: _SolverTable) -> int:
        cost = 0
        if guest.wheelchair and "accessible" not in table.tags:
            cost += _WHEELCHAIR_UNCERTAIN_PENALTY if guest.uncertain else _WHEELCHAIR_CONFIRMED_PENALTY
        if guest.age >= senior_age and "warm" not in table.tags:
            cost += _SENIOR_UNCERTAIN_PENALTY if guest.uncertain else _SENIOR_CONFIRMED_PENALTY
        return cost

    # Process larger families and families with accessibility/senior needs first
    ordered_families = sorted(
        family_member_indices,
        key=lambda members: (
            -sum(1 for g in members if guests[g].wheelchair),
            -len(members),
            -sum(1 for g in members if guests[g].age >= senior_age),
        ),
    )

    for fam_members in ordered_families:
        # Sort members within family so wheelchair & confirmed seniors get prime seats first
        sorted_members = sorted(
            fam_members,
            key=lambda g: (
                0 if guests[g].wheelchair else 1,
                0 if not guests[g].uncertain else 1,
                0 if guests[g].age >= senior_age else 1,
            ),
        )
        fam_used_tables: list[int] = []

        for g_idx in sorted_members:
            guest = guests[g_idx]
            best_t: int | None = None
            best_score: tuple[int, float, int, int] | None = None

            for t_idx, table in enumerate(tables):
                if not _can_sit(g_idx, t_idx):
                    continue
                same_fam_bonus = 0 if t_idx in fam_used_tables else 1
                dist_penalty = 0.0
                if same_fam_bonus and fam_used_tables:
                    dist_penalty = min(
                        _table_distance(table, tables[prev_t]) for prev_t in fam_used_tables
                    )
                trait_cost = _guest_penalty(guest, table)
                # Prefer already-used family table, then low trait penalty, then nearby table, then tighter fit
                score = (same_fam_bonus, dist_penalty, trait_cost, remaining_seats[t_idx])
                if best_score is None or score < best_score:
                    best_score = score
                    best_t = t_idx

            if best_t is not None:
                assigned[g_idx] = best_t
                table_occupants[best_t].add(g_idx)
                remaining_seats[best_t] -= 1
                if best_t not in fam_used_tables:
                    fam_used_tables.append(best_t)
            else:
                unseated.add(g_idx)

    return assigned, unseated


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

        # Adapt families/members -> solver guests (deduplicating any stray duplicate member IDs)
        guests: list[_SolverGuest] = []
        family_member_indices: list[list[int]] = []
        member_idx_by_id: dict[str, int] = {}

        for fam_idx, fam in enumerate(problem.get("families") or []):
            members_in_fam: list[int] = []
            for m in fam.get("members") or []:
                member_id = str(m["id"])
                if member_id in member_idx_by_id:
                    continue
                g_idx = len(guests)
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

        # Adapt tables -> solver tables with seat capacity & position
        tables: list[_SolverTable] = [
            _SolverTable(
                table_id=str(t["id"]),
                seats=max(0, int(t.get("seats", 8))),
                tags=frozenset(t.get("tags") or []),
                position=_parse_position(t.get("position")),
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
                    objective=float(len(unseated) * _UNSEATED_PENALTY),
                    solveMs=solve_ms,
                    notes=(
                        "No tables available for guests."
                        if unseated
                        else "No guests to seat."
                    ),
                ),
            )

        # Collect valid unique keep_apart pairs
        keep_apart_pairs: list[tuple[int, int]] = []
        keep_apart_adj: dict[int, set[int]] = defaultdict(set)
        seen_pairs: set[tuple[int, int]] = set()
        for c in problem.get("constraints") or []:
            if c.get("type") == "keep_apart":
                pair = c.get("memberIds") or []
                if len(pair) == 2:
                    a_id, b_id = str(pair[0]), str(pair[1])
                    if a_id in member_idx_by_id and b_id in member_idx_by_id:
                        ga = member_idx_by_id[a_id]
                        gb = member_idx_by_id[b_id]
                        if ga != gb:
                            canon = (min(ga, gb), max(ga, gb))
                            if canon not in seen_pairs:
                                seen_pairs.add(canon)
                                keep_apart_pairs.append(canon)
                                keep_apart_adj[ga].add(gb)
                                keep_apart_adj[gb].add(ga)

        # Fast greedy warm-start (used both as CP-SAT hint and timeout fallback)
        greedy_assigned, greedy_unseated = _greedy_warm_start(
            guests, tables, family_member_indices, keep_apart_adj, senior_age
        )

        model = cp_model.CpModel()
        num_guests = len(guests)
        num_tables = len(tables)

        x = [
            [model.new_bool_var(f"x_{g}_{t}") for t in range(num_tables)]
            for g in range(num_guests)
        ]
        unseated_vars = [model.new_bool_var(f"u_{g}") for g in range(num_guests)]
        table_used = [model.new_bool_var(f"used_{t}") for t in range(num_tables)]

        # Seed warm-start hints
        for g in range(num_guests):
            hint_t = greedy_assigned.get(g)
            model.add_hint(unseated_vars[g], 1 if hint_t is None else 0)
            for t in range(num_tables):
                model.add_hint(x[g][t], 1 if hint_t == t else 0)

        # 1. Each guest is seated at exactly one table or marked unseated
        for g in range(num_guests):
            model.add(sum(x[g][t] for t in range(num_tables)) + unseated_vars[g] == 1)

        # 2. Table seat capacity + used-table indicator
        for t in range(num_tables):
            occ_sum = sum(x[g][t] for g in range(num_guests))
            model.add(occ_sum <= tables[t].seats)
            model.add(occ_sum <= tables[t].seats * table_used[t])
            if tables[t].seats > 0:
                model.add(occ_sum >= table_used[t])

        # 3. Symmetry breaking across identical tables (same seats, tags, and no distinct position)
        identical_groups: dict[tuple[int, frozenset[str], tuple[float, float] | None], list[int]] = defaultdict(list)
        for t_idx, table in enumerate(tables):
            identical_groups[(table.seats, table.tags, table.position)].append(t_idx)
        for group in identical_groups.values():
            if len(group) > 1:
                for idx in range(len(group) - 1):
                    t_prev, t_curr = group[idx], group[idx + 1]
                    model.add(
                        sum(x[g][t_prev] for g in range(num_guests))
                        >= sum(x[g][t_curr] for g in range(num_guests))
                    )

        # 4. Hard keep_apart constraints
        for ga, gb in keep_apart_pairs:
            for t in range(num_tables):
                model.add(x[ga][t] + x[gb][t] <= 1)

        # 5. Objective: unseated >> wheelchair >> family unity/singletons >> senior >> table fill
        objective_terms: list[cp_model.LinearExpr] = []
        for g, guest in enumerate(guests):
            objective_terms.append(_UNSEATED_PENALTY * unseated_vars[g])
            w_pen = (
                _WHEELCHAIR_UNCERTAIN_PENALTY
                if guest.uncertain
                else _WHEELCHAIR_CONFIRMED_PENALTY
            )
            s_pen = (
                _SENIOR_UNCERTAIN_PENALTY
                if guest.uncertain
                else _SENIOR_CONFIRMED_PENALTY
            )
            for t, table in enumerate(tables):
                if guest.wheelchair and "accessible" not in table.tags:
                    objective_terms.append(w_pen * x[g][t])
                if guest.age >= senior_age and "warm" not in table.tags:
                    objective_terms.append(s_pen * x[g][t])

        for t in range(num_tables):
            objective_terms.append(_TABLE_USED_PENALTY * table_used[t])

        # Family unity, singleton avoidance, and nearby-table proximity for split families
        use_proximity = num_tables <= _MAX_TABLES_FOR_PAIRWISE_PROXIMITY and any(
            t.position is not None for t in tables
        )
        for fam_members in family_member_indices:
            if len(fam_members) <= 1:
                continue
            fam_at_tables: list[cp_model.IntVar] = []
            for t in range(num_tables):
                fam_at_t = model.new_bool_var(f"fam_{fam_members[0]}_{t}")
                fam_cnt = sum(x[g][t] for g in fam_members)
                model.add(fam_cnt <= len(fam_members) * fam_at_t)
                model.add(fam_cnt >= fam_at_t)
                objective_terms.append(_FAMILY_TABLE_SPLIT_PENALTY * fam_at_t)
                fam_at_tables.append(fam_at_t)

                # Penalize isolating a single member of a multi-person family at a table
                solo_t = model.new_bool_var(f"solo_{fam_members[0]}_{t}")
                # If fam_cnt == 1 then solo_t must be 1: fam_cnt >= 2 * fam_at_t - solo_t
                model.add(fam_cnt + solo_t >= 2 * fam_at_t)
                objective_terms.append(_FAMILY_SINGLETON_PENALTY * solo_t)

            if use_proximity:
                for t1 in range(num_tables):
                    if tables[t1].position is None:
                        continue
                    for t2 in range(t1 + 1, num_tables):
                        dist = _table_distance(tables[t1], tables[t2])
                        if dist <= 0.0:
                            continue
                        weight = max(1, int(round(dist * _PROXIMITY_WEIGHT)))
                        both = model.new_bool_var(f"prox_{fam_members[0]}_{t1}_{t2}")
                        model.add(both >= fam_at_tables[t1] + fam_at_tables[t2] - 1)
                        objective_terms.append(weight * both)

        model.minimize(sum(objective_terms))

        elapsed_build_sec = time.perf_counter() - started
        remaining_budget_sec = max(1.0, time_limit_sec - elapsed_build_sec)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = remaining_budget_sec
        solver.parameters.random_seed = seed
        solver.parameters.num_search_workers = 1
        solve_status = solver.solve(model)

        assignments: list[PlanAssignment] = []
        unseated: list[str] = []
        used_fallback = False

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
            # Fallback to greedy warm-start so timeout never returns 100% unseated
            used_fallback = True
            for g, guest in enumerate(guests):
                t_idx = greedy_assigned.get(g)
                if t_idx is not None:
                    assignments.append(
                        PlanAssignment(
                            memberId=guest.member_id,
                            tableId=tables[t_idx].table_id,
                            tentative=guest.uncertain,
                        )
                    )
                else:
                    unseated.append(guest.member_id)
            status_str = "infeasible" if unseated else "feasible"
            objective_val = float(len(unseated) * _UNSEATED_PENALTY)

        solve_ms = max(1, int((time.perf_counter() - started) * 1000))
        notes = (
            f"CP-SAT ({status_str}): seated {len(assignments)} guest(s) across {num_tables} table(s)."
            + (
                " Used greedy fallback after solver time limit."
                if used_fallback
                else (
                    " Stopped at time limit with best feasible plan."
                    if solve_status == cp_model.FEASIBLE
                    else ""
                )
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
