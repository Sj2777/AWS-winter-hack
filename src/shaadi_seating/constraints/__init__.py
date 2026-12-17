"""Extensible constraint registry for Shaadi Seating Optimization."""

from shaadi_seating.constraints.base import ConstraintContext, ConstraintRule
from shaadi_seating.constraints.hard import DEFAULT_HARD_TABLE_RULES, DEFAULT_HARD_SEAT_RULES
from shaadi_seating.constraints.soft import DEFAULT_SOFT_TABLE_RULES, DEFAULT_SOFT_SEAT_RULES

__all__ = [
    "ConstraintContext",
    "ConstraintRule",
    "DEFAULT_HARD_TABLE_RULES",
    "DEFAULT_HARD_SEAT_RULES",
    "DEFAULT_SOFT_TABLE_RULES",
    "DEFAULT_SOFT_SEAT_RULES",
]
