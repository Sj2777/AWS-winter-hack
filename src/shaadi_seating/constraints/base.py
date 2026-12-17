"""Base classes and context for extensible CP-SAT constraint rules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from ortools.sat.python import cp_model

from shaadi_seating.geometry import PrecomputedGeometry
from shaadi_seating.models import Guest, OptimizationWeights, Relationship


@dataclass
class ConstraintContext:
    """Shared CP-SAT modeling context passed to all hard and soft constraint rules."""

    model: cp_model.CpModel
    guests: list[Guest]
    guests_by_id: dict[str, Guest]
    relationships: list[Relationship]
    geometry: PrecomputedGeometry
    weights: OptimizationWeights

    # Stage 1: guest_id, table_id -> BoolVar
    x_table: dict[tuple[str, str], cp_model.IntVar] = field(default_factory=dict)

    # Stage 2: guest_id, seat_id -> BoolVar
    x_seat: dict[tuple[str, str], cp_model.IntVar] = field(default_factory=dict)

    # Tracked objective terms: (category_name, weighted_linear_expr)
    objective_terms: list[tuple[str, Any]] = field(default_factory=list)

    # Optional assumption literals for UNSAT diagnostics: label -> BoolVar
    assumptions: dict[str, cp_model.IntVar] = field(default_factory=dict)
    enable_assumptions: bool = False

    def add_objective_term(self, category: str, expr: Any) -> None:
        self.objective_terms.append((category, expr))

    def add_hard_constraint(self, ct: Any, label: str) -> None:
        """Add a hard constraint, optionally guarded by an assumption literal for diagnostics."""
        if self.enable_assumptions:
            lit = self.assumptions.get(label)
            if lit is None:
                lit = self.model.NewBoolVar(f"assume_{len(self.assumptions)}_{label[:30]}")
                self.assumptions[label] = lit
            self.model.Add(ct).OnlyEnforceIf(lit)
        else:
            self.model.Add(ct)


class ConstraintRule(ABC):
    """Protocol for modular, pluggable wedding seating constraints."""

    name: str
    is_hard: bool

    @abstractmethod
    def apply(self, ctx: ConstraintContext) -> None:
        """Apply this rule's constraints or objective terms to the CP-SAT context."""
