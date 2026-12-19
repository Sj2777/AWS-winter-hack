"""Tiny in-memory plan repository for plan operation tests."""

from __future__ import annotations

import copy
from typing import Any


class FakePlanRepo:
    def __init__(self) -> None:
        self._plans: dict[str, dict[str, Any]] = {}
        self._published: dict[str, dict[str, Any]] = {}

    def save_plan(self, event_id: str, plan: dict[str, Any]) -> None:
        self._plans[event_id] = copy.deepcopy(plan)

    def get_latest_plan(self, event_id: str) -> dict[str, Any] | None:
        plan = self._plans.get(event_id)
        return copy.deepcopy(plan) if plan is not None else None

    def save_published_plan(self, event_id: str, plan: dict[str, Any]) -> None:
        self._published[event_id] = copy.deepcopy(plan)

    def get_published_plan(self, event_id: str) -> dict[str, Any] | None:
        plan = self._published.get(event_id)
        return copy.deepcopy(plan) if plan is not None else None
