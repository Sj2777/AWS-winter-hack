# Phase 2 Hand-off Guide

Phase 1 intentionally stubs plan generation while keeping the solver input and plan storage seams ready for Phase 2.

## 1. Problem Builder Seam (`build_problem`)

- Location: `backend/app/domain/services/problem_builder.py`
- Signature: `build_problem(event: Event, settings: Settings | None = None) -> dict[str, Any]`
- Output matches `ProblemInput` in `contracts/openapi.yaml` and `contracts/examples/solver-input.example.json`:
  - `families`: event families and members (`id`, `name`, `members[{id, name, age, uncertain, wheelchair}]`)
  - `constraints`: `[{id, type, memberIds}]`
  - `tables`: `[{id, seats, tags, position?}]` (`label` is stripped; `position` is omitted when `None`)
  - `settings`: `{"seniorAge": settings.senior_age}` (default `60`)
  - `params`: `{"timeLimitSec": settings.solver_time_limit_sec, "seed": settings.solver_seed}` (defaults `15`, `42`)
- Debug endpoint: `GET /api/v1/events/{id}/debug/problem` (`backend/app/api/debug.py`), mounted **only** when `DEBUG_ROUTES=true` (always `"false"` in deployed `infra/template.yaml`).

## 2. `PlanGenerator` Protocol (`backend/app/plans/`)

- Location: `backend/app/plans/generator.py`
- Protocol:
  ```python
  class PlanGenerator(Protocol):
      def generate(self, problem: dict[str, Any]) -> Plan: ...
  ```
- Phase 1 wires `NotAvailableGenerator` in `backend/app/main.py` (`application.state.plan_generator`), which raises `PlanGenerationUnavailableError` → `501 plan_generation_unavailable`.
- To enable Phase 2 solving, implement `PlanGenerator` (e.g., an OR-Tools CP-SAT solver consuming the `dict` from `build_problem`) and swap `application.state.plan_generator` in `create_app()`.

## 3. Plan Models, Staleness & DynamoDB Slot

- Models in `backend/app/domain/models.py`: `Plan`, `PlanAssignment`, `PlanStats`, `LatestPlanResponse`.
- Staleness helper: `is_plan_stale(plan, event)` computes `plan.based_on_revision != event.revision`.
- `GET /api/v1/events/{id}/plans/latest` returns `{"plan": null}` in Phase 1; in Phase 2 it should load the latest `PLAN#<version>` item and populate `stale` using `is_plan_stale`.
- DynamoDB single-table slot: store plans under `PK = EVENT#<eventId>`, `SK = PLAN#<version>` (or `PLAN#<zero-padded-version>` for lexicographical latest lookup via `Query` with `ScanIndexForward=False, Limit=1`).
- Event deletion (`DELETE /api/v1/events/{id}`) should be extended in Phase 2 to also delete any `PLAN#*` items under `PK = EVENT#<eventId>`.
