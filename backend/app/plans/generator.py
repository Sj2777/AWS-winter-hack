"""PlanGenerator protocol and Phase 1 NotAvailableGenerator stub."""

from __future__ import annotations

from typing import Any, Protocol

from app.domain.models import Plan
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
