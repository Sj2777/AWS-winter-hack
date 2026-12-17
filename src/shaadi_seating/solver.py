"""Hierarchical two-stage OR-Tools CP-SAT solver for Shaadi Seating Optimization."""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Optional
from ortools.sat.python import cp_model

from shaadi_seating.constraints.base import ConstraintContext, ConstraintRule
from shaadi_seating.constraints.hard import DEFAULT_HARD_SEAT_RULES, DEFAULT_HARD_TABLE_RULES
from shaadi_seating.constraints.soft import DEFAULT_SOFT_SEAT_RULES, DEFAULT_SOFT_TABLE_RULES
from shaadi_seating.geometry import PrecomputedGeometry
from shaadi_seating.models import (
    Guest,
    OptimizationWeights,
    RSVPStatus,
    Relationship,
    SeatingSolution,
    VenueLayout,
)


@dataclass
class SolverConfig:
    """Configuration for the two-stage CP-SAT solver."""

    stage1_time_limit_sec: float = 10.0
    stage2_time_limit_sec: float = 2.0
    num_workers: int = 8
    enable_diagnostics_on_infeasible: bool = True


class ShaadiSeatingSolver:
    """Production-grade hierarchical CP-SAT seating optimizer with warm-start & diagnostics."""

    def __init__(
        self,
        config: Optional[SolverConfig] = None,
        hard_table_rules: Optional[list[ConstraintRule]] = None,
        soft_table_rules: Optional[list[ConstraintRule]] = None,
        hard_seat_rules: Optional[list[ConstraintRule]] = None,
        soft_seat_rules: Optional[list[ConstraintRule]] = None,
    ) -> None:
        self.config = config or SolverConfig()
        self.hard_table_rules = list(hard_table_rules or DEFAULT_HARD_TABLE_RULES)
        self.soft_table_rules = list(soft_table_rules or DEFAULT_SOFT_TABLE_RULES)
        self.hard_seat_rules = list(hard_seat_rules or DEFAULT_HARD_SEAT_RULES)
        self.soft_seat_rules = list(soft_seat_rules or DEFAULT_SOFT_SEAT_RULES)

    def add_rule(self, rule: ConstraintRule, stage: str = "table") -> None:
        """Register a custom cultural or practical constraint rule dynamically."""
        if stage == "table":
            if rule.is_hard:
                self.hard_table_rules.append(rule)
            else:
                self.soft_table_rules.append(rule)
        elif stage == "seat":
            if rule.is_hard:
                self.hard_seat_rules.append(rule)
            else:
                self.soft_seat_rules.append(rule)
        else:
            raise ValueError(f"Unknown stage '{stage}', expected 'table' or 'seat'")

    def solve(
        self,
        guests: list[Guest],
        relationships: list[Relationship],
        venue: VenueLayout,
        weights: Optional[OptimizationWeights] = None,
        previous_solution: Optional[SeatingSolution] = None,
        fixed_guest_ids: Optional[set[str]] = None,
        soft_anchor_previous: bool = False,
    ) -> SeatingSolution:
        """Solve table-level then seat-level assignment, supporting warm-start & incremental updates."""
        t_start = time.perf_counter()
        weights = weights or OptimizationWeights()
        active_guests = [g for g in guests if g.rsvp_status != RSVPStatus.CANCELLED]
        guests_by_id = {g.id: g for g in active_guests}
        geometry = PrecomputedGeometry.from_venue(venue)

        # --- Stage 1: Table-Level Assignment ---
        stage1_status, table_assignments, s1_obj, s1_breakdown, diagnostics = self._solve_stage1(
            guests=active_guests,
            guests_by_id=guests_by_id,
            relationships=relationships,
            geometry=geometry,
            weights=weights,
            previous_solution=previous_solution,
            fixed_guest_ids=fixed_guest_ids,
            soft_anchor_previous=soft_anchor_previous,
        )

        if stage1_status not in ("OPTIMAL", "FEASIBLE"):
            return SeatingSolution(
                status=stage1_status,
                solve_time_sec=round(time.perf_counter() - t_start, 3),
                objective_value=0.0,
                diagnostic_conflicts=diagnostics,
            )

        # --- Stage 2: Seat-Level Assignment ---
        # If any guest has cross-table spatial safety constraints (is_womanizer_risk),
        # solve Stage 2 globally across all assigned table-seat pairs (~2.5k-4.5k vars, <0.2s)
        # so back-of-chair neighbors at adjacent tables are strictly enforced.
        has_cross_table_seat_rules = any(g.is_womanizer_risk for g in active_guests)

        seat_assignments: dict[str, str] = {}
        s2_total_obj = 0.0
        combined_breakdown = dict(s1_breakdown)

        if has_cross_table_seat_rules:
            s2_status, seat_assignments, s2_total_obj, s2_bd, s2_diag = self._solve_stage2_global(
                guests=active_guests,
                guests_by_id=guests_by_id,
                table_assignments=table_assignments,
                relationships=relationships,
                geometry=geometry,
                weights=weights,
                previous_solution=previous_solution,
            )
            if s2_status not in ("OPTIMAL", "FEASIBLE"):
                return SeatingSolution(
                    status=f"STAGE2_{s2_status}",
                    solve_time_sec=round(time.perf_counter() - t_start, 3),
                    objective_value=s1_obj,
                    table_assignments=table_assignments,
                    diagnostic_conflicts=s2_diag,
                )
            for k, v in s2_bd.items():
                combined_breakdown[k] = combined_breakdown.get(k, 0.0) + v
        else:
            guests_per_table: dict[str, list[Guest]] = defaultdict(list)
            for g in active_guests:
                t_id = table_assignments[g.id]
                guests_per_table[t_id].append(g)

            for t_id, t_guests in guests_per_table.items():
                s2_status, t_seats_map, t_obj, t_bd, t_diag = self._solve_stage2_table(
                    table_id=t_id,
                    table_guests=t_guests,
                    guests_by_id=guests_by_id,
                    relationships=relationships,
                    geometry=geometry,
                    weights=weights,
                    previous_solution=previous_solution,
                )
                if s2_status not in ("OPTIMAL", "FEASIBLE"):
                    return SeatingSolution(
                        status=f"STAGE2_{s2_status}_AT_{t_id}",
                        solve_time_sec=round(time.perf_counter() - t_start, 3),
                        objective_value=s1_obj,
                        table_assignments=table_assignments,
                        diagnostic_conflicts=t_diag,
                    )
                seat_assignments.update(t_seats_map)
                s2_total_obj += t_obj
                for k, v in t_bd.items():
                    combined_breakdown[k] = combined_breakdown.get(k, 0.0) + v

        moved_guests: list[str] = []
        if previous_solution:
            for g in active_guests:
                prev_t = previous_solution.table_assignments.get(g.id)
                if prev_t is not None and prev_t != table_assignments.get(g.id):
                    moved_guests.append(g.id)

        return SeatingSolution(
            status=stage1_status,
            solve_time_sec=round(time.perf_counter() - t_start, 3),
            objective_value=round(s1_obj + s2_total_obj, 2),
            seat_assignments=seat_assignments,
            table_assignments=table_assignments,
            objective_breakdown=combined_breakdown,
            moved_guests=moved_guests,
        )

    def _solve_stage1(
        self,
        guests: list[Guest],
        guests_by_id: dict[str, Guest],
        relationships: list[Relationship],
        geometry: PrecomputedGeometry,
        weights: OptimizationWeights,
        previous_solution: Optional[SeatingSolution],
        fixed_guest_ids: Optional[set[str]],
        soft_anchor_previous: bool,
        enable_assumptions: bool = False,
    ) -> tuple[str, dict[str, str], float, dict[str, float], list[str]]:
        model = cp_model.CpModel()
        table_ids = list(geometry.tables_by_id.keys())
        x_table: dict[tuple[str, str], cp_model.IntVar] = {
            (g.id, t_id): model.NewBoolVar(f"xt_{g.id}_{t_id}")
            for g in guests
            for t_id in table_ids
        }

        ctx = ConstraintContext(
            model=model,
            guests=guests,
            guests_by_id=guests_by_id,
            relationships=relationships,
            geometry=geometry,
            weights=weights,
            x_table=x_table,
            enable_assumptions=enable_assumptions,
        )

        for rule in self.hard_table_rules:
            rule.apply(ctx)

        if not enable_assumptions:
            for rule in self.soft_table_rules:
                rule.apply(ctx)

        # Warm-start hints, hard locks on fixed guests, and soft stability anchors
        if previous_solution:
            for g in guests:
                prev_t = previous_solution.table_assignments.get(g.id)
                if prev_t and (g.id, prev_t) in x_table:
                    for t_id in table_ids:
                        model.AddHint(x_table[(g.id, t_id)], 1 if t_id == prev_t else 0)
                    if fixed_guest_ids and g.id in fixed_guest_ids:
                        ctx.add_hard_constraint(x_table[(g.id, prev_t)] == 1, f"fixed_{g.id}")
                    elif soft_anchor_previous and weights.stability_anchor_bonus > 0:
                        ctx.add_objective_term(
                            "stability_anchor",
                            weights.stability_anchor_bonus * x_table[(g.id, prev_t)],
                        )

        if enable_assumptions:
            model.AddAssumptions(list(ctx.assumptions.values()))
        elif ctx.objective_terms:
            model.Maximize(sum(expr for _, expr in ctx.objective_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.config.stage1_time_limit_sec
        solver.parameters.num_search_workers = self.config.num_workers
        status = solver.Solve(model)
        status_name = solver.StatusName(status)

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            assignments: dict[str, str] = {}
            for g in guests:
                for t_id in table_ids:
                    if solver.Value(x_table[(g.id, t_id)]) == 1:
                        assignments[g.id] = t_id
                        break
            breakdown: dict[str, float] = defaultdict(float)
            for cat, expr in ctx.objective_terms:
                breakdown[cat] += float(solver.Value(expr))
            return status_name, assignments, float(solver.ObjectiveValue()), dict(breakdown), []

        # If infeasible and diagnostics enabled, run assumption-based conflict extraction
        if status == cp_model.INFEASIBLE and not enable_assumptions and self.config.enable_diagnostics_on_infeasible:
            _, _, _, _, diag = self._solve_stage1(
                guests=guests,
                guests_by_id=guests_by_id,
                relationships=relationships,
                geometry=geometry,
                weights=weights,
                previous_solution=previous_solution,
                fixed_guest_ids=fixed_guest_ids,
                soft_anchor_previous=False,
                enable_assumptions=True,
            )
            return status_name, {}, 0.0, {}, diag

        if enable_assumptions and status == cp_model.INFEASIBLE:
            lit_to_label = {lit.Index(): label for label, lit in ctx.assumptions.items()}
            bad = [lit_to_label[idx] for idx in solver.SufficientAssumptionsForInfeasibility() if idx in lit_to_label]
            return status_name, {}, 0.0, {}, bad

        return status_name, {}, 0.0, {}, []

    def _solve_stage2_table(
        self,
        table_id: str,
        table_guests: list[Guest],
        guests_by_id: dict[str, Guest],
        relationships: list[Relationship],
        geometry: PrecomputedGeometry,
        weights: OptimizationWeights,
        previous_solution: Optional[SeatingSolution],
    ) -> tuple[str, dict[str, str], float, dict[str, float], list[str]]:
        if not table_guests:
            return "OPTIMAL", {}, 0.0, {}, []

        model = cp_model.CpModel()
        seats = geometry.table_seats[table_id]
        x_seat: dict[tuple[str, str], cp_model.IntVar] = {
            (g.id, s.id): model.NewBoolVar(f"xs_{g.id}_{s.id}")
            for g in table_guests
            for s in seats
        }

        t_guest_ids = {g.id for g in table_guests}
        t_rels = [r for r in relationships if r.guest_a in t_guest_ids and r.guest_b in t_guest_ids]

        ctx = ConstraintContext(
            model=model,
            guests=table_guests,
            guests_by_id={g.id: g for g in table_guests},
            relationships=t_rels,
            geometry=geometry,
            weights=weights,
            x_seat=x_seat,
        )

        for rule in self.hard_seat_rules:
            rule.apply(ctx)
        for rule in self.soft_seat_rules:
            rule.apply(ctx)

        if previous_solution:
            for g in table_guests:
                prev_s = previous_solution.seat_assignments.get(g.id)
                if prev_s and (g.id, prev_s) in x_seat:
                    for s in seats:
                        model.AddHint(x_seat[(g.id, s.id)], 1 if s.id == prev_s else 0)

        if ctx.objective_terms:
            model.Maximize(sum(expr for _, expr in ctx.objective_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.config.stage2_time_limit_sec
        solver.parameters.num_search_workers = 1  # Small per-table subproblem: single-thread is fastest
        status = solver.Solve(model)
        status_name = solver.StatusName(status)

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            seat_map: dict[str, str] = {}
            for g in table_guests:
                for s in seats:
                    if solver.Value(x_seat[(g.id, s.id)]) == 1:
                        seat_map[g.id] = s.id
                        break
            breakdown: dict[str, float] = defaultdict(float)
            for cat, expr in ctx.objective_terms:
                breakdown[cat] += float(solver.Value(expr))
            return status_name, seat_map, float(solver.ObjectiveValue()), dict(breakdown), []

        return status_name, {}, 0.0, {}, [f"Seat assignment failed at table {table_id}"]

    def _solve_stage2_global(
        self,
        guests: list[Guest],
        guests_by_id: dict[str, Guest],
        table_assignments: dict[str, str],
        relationships: list[Relationship],
        geometry: PrecomputedGeometry,
        weights: OptimizationWeights,
        previous_solution: Optional[SeatingSolution],
    ) -> tuple[str, dict[str, str], float, dict[str, float], list[str]]:
        """Global Stage 2 seat solve across all tables (enforces cross-table back-of-chair safety)."""
        model = cp_model.CpModel()
        x_seat: dict[tuple[str, str], cp_model.IntVar] = {}
        for g in guests:
            t_id = table_assignments[g.id]
            for s in geometry.table_seats[t_id]:
                x_seat[(g.id, s.id)] = model.NewBoolVar(f"xsg_{g.id}_{s.id}")

        same_table_rels = [
            r for r in relationships
            if r.guest_a in guests_by_id
            and r.guest_b in guests_by_id
            and table_assignments.get(r.guest_a) == table_assignments.get(r.guest_b)
        ]

        ctx = ConstraintContext(
            model=model,
            guests=guests,
            guests_by_id=guests_by_id,
            relationships=same_table_rels,
            geometry=geometry,
            weights=weights,
            x_seat=x_seat,
        )

        for rule in self.hard_seat_rules:
            rule.apply(ctx)
        for rule in self.soft_seat_rules:
            rule.apply(ctx)

        if previous_solution:
            for g in guests:
                prev_s = previous_solution.seat_assignments.get(g.id)
                t_id = table_assignments[g.id]
                if prev_s and (g.id, prev_s) in x_seat:
                    for s in geometry.table_seats[t_id]:
                        model.AddHint(x_seat[(g.id, s.id)], 1 if s.id == prev_s else 0)

        if ctx.objective_terms:
            model.Maximize(sum(expr for _, expr in ctx.objective_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(self.config.stage2_time_limit_sec, 5.0)
        solver.parameters.num_search_workers = self.config.num_workers
        status = solver.Solve(model)
        status_name = solver.StatusName(status)

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            seat_map: dict[str, str] = {}
            for g in guests:
                t_id = table_assignments[g.id]
                for s in geometry.table_seats[t_id]:
                    if solver.Value(x_seat[(g.id, s.id)]) == 1:
                        seat_map[g.id] = s.id
                        break
            breakdown: dict[str, float] = defaultdict(float)
            for cat, expr in ctx.objective_terms:
                breakdown[cat] += float(solver.Value(expr))
            return status_name, seat_map, float(solver.ObjectiveValue()), dict(breakdown), []

        return status_name, {}, 0.0, {}, ["Global Stage 2 seat assignment failed"]
