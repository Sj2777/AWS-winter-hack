"""Persistent local development repository with per-event guest CSV files."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from app.domain.models import Blueprint, Event, Plan
from app.domain.services.guest_csv import export_guests_csv
from app.repo.base import UNSET
from app.repo.memory import InMemoryEventRepository


class LocalCsvEventRepository(InMemoryEventRepository):
    """Keep local events and their guest CSVs across server restarts."""

    def __init__(self, directory: Path) -> None:
        super().__init__()
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        from app.repo.base import StoredEvent

        for path in directory.glob("e_*.json"):
            if path.name.endswith(".plan.json"):
                continue
            import json

            record = json.loads(path.read_text(encoding="utf-8"))
            event = Event.model_validate(record["event"])
            self._events[event.id] = StoredEvent(record["owner"], event)
            plan_path = directory / f"{event.id}.plan.json"
            if plan_path.exists():
                self._plans[event.id] = Plan.model_validate_json(plan_path.read_text(encoding="utf-8"))

    def _write(self, path: Path, content: str) -> None:
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=self.directory, delete=False
        ) as handle:
            temp = Path(handle.name)
            handle.write(content)
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    def _persist(self, event_id: str) -> None:
        import json

        stored = self._events[event_id]
        event = stored.event
        self._write(
            self.directory / f"{event_id}.json",
            json.dumps({"owner": stored.owner_id, "event": event.model_dump(mode="json", by_alias=True)}),
        )
        self._write(self.directory / f"{event_id}.csv", export_guests_csv(event))

    def create(self, user_id: str, event: Event) -> Event:
        with self._lock:
            result = super().create(user_id, event)
            self._persist(event.id)
            return result

    def get(self, event_id: str):
        with self._lock:
            return super().get(event_id)

    def save_inputs(self, event: Event, expected_revision: int) -> Event:
        with self._lock:
            result = super().save_inputs(event, expected_revision)
            self._persist(event.id)
            return result

    def update_metadata(self, event_id, *, name=UNSET, date=UNSET, updated_at):
        with self._lock:
            result = super().update_metadata(event_id, name=name, date=date, updated_at=updated_at)
            self._persist(event_id)
            return result

    def set_blueprint(self, event_id: str, blueprint: Blueprint | None, *, updated_at):
        with self._lock:
            result = super().set_blueprint(event_id, blueprint, updated_at=updated_at)
            self._persist(event_id)
            return result

    def save_plan(self, event_id: str, plan: Plan) -> Plan:
        with self._lock:
            result = super().save_plan(event_id, plan)
            self._write(self.directory / f"{event_id}.plan.json", result.model_dump_json(by_alias=True))
            return result

    def delete(self, event_id: str) -> bool:
        with self._lock:
            deleted = super().delete(event_id)
            if deleted:
                for suffix in (".json", ".csv", ".plan.json"):
                    (self.directory / f"{event_id}{suffix}").unlink(missing_ok=True)
            return deleted
