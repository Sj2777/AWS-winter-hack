"""Pydantic domain models matching contracts/openapi.yaml."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

EventId = Annotated[str, Field(pattern=r"^e_[A-Za-z0-9]{6,32}$")]
TableId = Annotated[str, Field(pattern=r"^t_[A-Za-z0-9]{6,32}$")]
FamilyId = Annotated[str, Field(pattern=r"^f_[A-Za-z0-9]{6,32}$")]
MemberId = Annotated[str, Field(pattern=r"^m_[A-Za-z0-9]{6,32}$")]
ConstraintId = Annotated[str, Field(pattern=r"^c_[A-Za-z0-9]{6,32}$")]

TableTag = Literal["warm", "accessible"]
BlueprintContentType = Literal["image/png", "image/jpeg", "image/webp"]
Gender = Literal["male", "female", "other"]
WeddingSide = Literal["bride", "groom"]
ConstraintType = Literal["keep_apart", "dispute"]

MAX_TABLES_PER_EVENT = 300
MAX_MEMBERS_PER_EVENT = 1000
MAX_MEMBERS_PER_FAMILY = 30
MAX_EVENTS_PER_USER = 25
MAX_BLUEPRINT_BYTES = 5 * 1024 * 1024


def _normalize_str_list(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        trimmed = item.strip()
        if not trimmed:
            continue
        key = trimmed.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(trimmed[:40])
    return cleaned or None


class ContractModel(BaseModel):
    """Base model enforcing strict contract schema rules."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
    )


class HealthResponse(ContractModel):
    """Liveness check response."""

    status: Literal["ok"] = "ok"


class Member(ContractModel):
    """A wedding guest belonging to a family."""

    id: MemberId
    name: str = Field(min_length=1, max_length=80)
    age: int = Field(ge=0, le=120)
    uncertain: bool
    wheelchair: bool
    gender: Gender | None = None
    community: str | None = Field(default=None, min_length=1, max_length=80)
    languages: list[str] | None = Field(default=None, max_length=20)
    relation: str | None = Field(default=None, min_length=1, max_length=80)
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    traits: list[str] | None = Field(default=None, max_length=20)
    rsvp_note: str | None = Field(default=None, alias="rsvpNote", max_length=1000)

    @field_validator("gender", mode="before")
    @classmethod
    def _normalize_gender(cls, value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        norm = value.strip().lower()
        if not norm:
            return None
        if norm in {"m", "male", "man", "boy"}:
            return "male"
        if norm in {"f", "female", "woman", "girl"}:
            return "female"
        if norm in {"other", "non-binary", "nonbinary", "nb"}:
            return "other"
        return value

    @field_validator("family_side", mode="before")
    @classmethod
    def _normalize_family_side(cls, value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        norm = value.strip().lower()
        if not norm:
            return None
        if norm == "bridegroom":
            return "groom"
        return norm

    @field_validator("community", "relation", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        trimmed = value.strip()
        return trimmed or None

    @field_validator("languages", "traits", mode="before")
    @classmethod
    def _normalize_optional_list(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, list):
            return _normalize_str_list([str(v) for v in value])
        return value

    @model_serializer(mode="wrap")
    def _serialize_without_null_metadata(
        self,
        handler: SerializerFunctionWrapHandler,
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ("gender", "community", "languages", "relation", "familySide", "traits", "rsvpNote"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class Family(ContractModel):
    """A family group of guests."""

    id: FamilyId
    name: str = Field(min_length=1, max_length=80)
    members: list[Member] = Field(max_length=MAX_MEMBERS_PER_FAMILY)


class Constraint(ContractModel):
    """A seating constraint between members."""

    id: ConstraintId
    type: ConstraintType
    member_ids: list[MemberId] = Field(alias="memberIds", min_length=2, max_length=2)

    @field_validator("member_ids")
    @classmethod
    def _validate_unique_member_ids(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("memberIds must contain distinct member IDs.")
        return value


class Position(ContractModel):
    """Normalised (0..1) table coordinates on a hall blueprint."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)


class Table(ContractModel):
    """A seating table in the hall."""

    id: TableId
    label: str = Field(min_length=1, max_length=40)
    seats: int = Field(ge=1, le=30)
    tags: list[TableTag] = Field(max_length=2)
    position: Position | None = None

    @field_validator("tags")
    @classmethod
    def _validate_unique_tags(cls, value: list[TableTag]) -> list[TableTag]:
        if len(set(value)) != len(value):
            raise ValueError("tags must not contain duplicates.")
        return value

    @model_serializer(mode="wrap")
    def _serialize_without_null_position(
        self,
        handler: SerializerFunctionWrapHandler,
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.position is None:
            data.pop("position", None)
        return data


class Settings(ContractModel):
    """Event-level seating settings."""

    expected_guests: int | None = Field(alias="expectedGuests", ge=0, le=5000)
    default_seats_per_table: int = Field(alias="defaultSeatsPerTable", ge=1, le=30)


class Blueprint(ContractModel):
    """Uploaded hall blueprint metadata."""

    key: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    content_type: BlueprintContentType = Field(alias="contentType")


class Event(ContractModel):
    """Full event domain object."""

    id: EventId
    name: str = Field(min_length=1, max_length=80)
    date: dt.date | None = None
    revision: int = Field(ge=0)
    created_at: dt.datetime = Field(alias="createdAt")
    updated_at: dt.datetime = Field(alias="updatedAt")
    settings: Settings
    tables: list[Table] = Field(max_length=MAX_TABLES_PER_EVENT)
    blueprint: Blueprint | None
    families: list[Family]
    constraints: list[Constraint]

    @model_validator(mode="after")
    def _validate_member_limit(self) -> Event:
        total_members = sum(len(family.members) for family in self.families)
        if total_members > MAX_MEMBERS_PER_EVENT:
            raise ValueError(
                f"Total members ({total_members}) exceeds maximum of {MAX_MEMBERS_PER_EVENT}."
            )
        return self


class EventSummary(ContractModel):
    """Dashboard summary for an event."""

    id: EventId
    name: str = Field(min_length=1, max_length=80)
    date: dt.date | None = None
    updated_at: dt.datetime = Field(alias="updatedAt")
    member_count: int = Field(alias="memberCount", ge=0)
    table_count: int = Field(alias="tableCount", ge=0)


class CreateEventRequest(ContractModel):
    """Payload for POST /events."""

    name: str = Field(min_length=1, max_length=80)
    date: dt.date | None = None


class UpdateEventRequest(ContractModel):
    """Payload for PATCH /events/{id} (at least one field required)."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    date: dt.date | None = None

    @model_validator(mode="after")
    def _validate_non_empty_and_non_null_name(self) -> UpdateEventRequest:
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null.")
        return self


class SaveSetupRequest(ContractModel):
    """Payload for PUT /events/{id}/setup."""

    settings: Settings
    tables: list[Table] = Field(max_length=MAX_TABLES_PER_EVENT)

    @model_validator(mode="after")
    def _validate_unique_table_ids(self) -> SaveSetupRequest:
        seen: set[str] = set()
        for table in self.tables:
            if table.id in seen:
                raise ValueError(f"Duplicate table ID: {table.id}")
            seen.add(table.id)
        return self


class SaveGuestsRequest(ContractModel):
    """Payload for PUT /events/{id}/guests."""

    families: list[Family]
    constraints: list[Constraint]

    @model_validator(mode="after")
    def _validate_ids_and_constraint_refs(self) -> SaveGuestsRequest:
        family_ids: set[str] = set()
        member_ids: set[str] = set()
        for family in self.families:
            if family.id in family_ids:
                raise ValueError(f"Duplicate family ID: {family.id}")
            family_ids.add(family.id)
            for member in family.members:
                if member.id in member_ids:
                    raise ValueError(f"Duplicate member ID: {member.id}")
                member_ids.add(member.id)

        constraint_ids: set[str] = set()
        for constraint in self.constraints:
            if constraint.id in constraint_ids:
                raise ValueError(f"Duplicate constraint ID: {constraint.id}")
            constraint_ids.add(constraint.id)
            for mid in constraint.member_ids:
                if mid not in member_ids:
                    raise ValueError(
                        f"Constraint {constraint.id} references unknown member ID: {mid}"
                    )
        return self


class ImportPreviewRequest(ContractModel):
    """Payload for POST /events/{id}/guests/import-preview."""

    csv: str


class ImportIssue(ContractModel):
    """A row-level error or warning from CSV import preview."""

    row: int = Field(ge=1)
    column: str | None = Field(default=None, min_length=1)
    message: str = Field(min_length=1)

    @model_serializer(mode="wrap")
    def _serialize_without_null_column(
        self,
        handler: SerializerFunctionWrapHandler,
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.column is None:
            data.pop("column", None)
        return data


class ImportPreviewResponse(ContractModel):
    """Response for POST /events/{id}/guests/import-preview."""

    families: list[Family]
    errors: list[ImportIssue]
    warnings: list[ImportIssue]


class BlueprintUploadRequest(ContractModel):
    """Payload for POST /events/{id}/blueprint/upload."""

    filename: str = Field(min_length=1)
    content_type: BlueprintContentType = Field(alias="contentType")
    size_bytes: int = Field(alias="sizeBytes", ge=1)


class BlueprintUploadResponse(ContractModel):
    """Response for POST /events/{id}/blueprint/upload."""

    url: str = Field(min_length=1)
    fields: dict[str, str]
    key: str = Field(min_length=1)


class BlueprintUrlResponse(ContractModel):
    """Response for GET /events/{id}/blueprint."""

    url: str = Field(min_length=1)


ReadinessSeverity = Literal["error", "warning", "info"]
ReadinessCode = Literal[
    "no_tables",
    "no_guests",
    "over_capacity",
    "expected_guests_mismatch",
    "no_accessible_tables",
    "no_warm_tables",
    "few_warm_seats",
    "low_buffer",
]


class ReadinessCounts(ContractModel):
    """Guest counts in readiness summary."""

    families: int = Field(ge=0)
    members: int = Field(ge=0)
    confirmed: int = Field(ge=0)
    uncertain: int = Field(ge=0)
    seniors: int = Field(ge=0)
    wheelchair: int = Field(ge=0)


class ReadinessCapacity(ContractModel):
    """Table and seat capacity in readiness summary."""

    tables: int = Field(ge=0)
    seats: int = Field(ge=0)
    warm_tables: int = Field(alias="warmTables", ge=0)
    warm_seats: int = Field(alias="warmSeats", ge=0)
    accessible_tables: int = Field(alias="accessibleTables", ge=0)
    accessible_seats: int = Field(alias="accessibleSeats", ge=0)


class ReadinessIssue(ContractModel):
    """A single readiness error, warning, or informational issue."""

    severity: ReadinessSeverity
    code: ReadinessCode
    message: str = Field(min_length=1)


class Readiness(ContractModel):
    """Response for GET /events/{id}/readiness."""

    revision: int = Field(ge=0)
    counts: ReadinessCounts
    capacity: ReadinessCapacity
    issues: list[ReadinessIssue]
    ready: bool


PlanSolveStatus = Literal["optimal", "feasible", "infeasible", "timeout"]


class PlanAssignment(ContractModel):
    """A single member-to-table assignment inside a Plan."""

    member_id: MemberId = Field(alias="memberId")
    table_id: TableId = Field(alias="tableId")
    tentative: bool


class PlanStats(ContractModel):
    """Solver statistics for a generated Plan."""

    status: PlanSolveStatus
    objective: float
    solve_ms: int = Field(alias="solveMs", ge=0)
    notes: str


class Plan(ContractModel):
    """Generated seating plan record (Phase 2)."""

    id: str = Field(min_length=1)
    event_id: EventId = Field(alias="eventId")
    version: int = Field(ge=1)
    based_on_revision: int = Field(alias="basedOnRevision", ge=0)
    stale: bool
    assignments: list[PlanAssignment]
    unseated: list[MemberId]
    unseated_reasons: dict[str, str] = Field(default_factory=dict, alias="unseatedReasons")
    stats: PlanStats


def is_plan_stale(plan: Plan, event: Event) -> bool:
    """Return True if the event has changed since the plan was generated."""
    return plan.based_on_revision != event.revision


class LatestPlanResponse(ContractModel):
    """Response for GET /events/{id}/plans/latest."""

    plan: Plan | None


class ProblemTable(ContractModel):
    """Table representation in solver ProblemInput."""

    id: TableId
    seats: int = Field(ge=1, le=30)
    tags: list[TableTag] = Field(max_length=2)
    position: Position | None = None

    @field_validator("tags")
    @classmethod
    def _validate_unique_tags(cls, value: list[TableTag]) -> list[TableTag]:
        if len(set(value)) != len(value):
            raise ValueError("tags must not contain duplicates.")
        return value

    @model_serializer(mode="wrap")
    def _serialize_without_null_position(
        self,
        handler: SerializerFunctionWrapHandler,
    ) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.position is None:
            data.pop("position", None)
        return data


class ProblemSettings(ContractModel):
    """Solver settings block."""

    senior_age: int = Field(alias="seniorAge", ge=0)


class ProblemParams(ContractModel):
    """Solver execution parameters."""

    time_limit_sec: int = Field(alias="timeLimitSec", ge=0)
    seed: int


class ProblemInput(ContractModel):
    """Solver problem input shape (Phase 2 hand-off)."""

    families: list[Family]
    constraints: list[Constraint]
    tables: list[ProblemTable] = Field(max_length=MAX_TABLES_PER_EVENT)
    settings: ProblemSettings
    params: ProblemParams
