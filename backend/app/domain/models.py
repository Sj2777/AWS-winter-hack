"""Pydantic domain models matching contracts/openapi.yaml."""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)

EventId = Annotated[str, Field(pattern=r"^e_[A-Za-z0-9]{6,32}$")]
TableId = Annotated[str, Field(pattern=r"^t_[A-Za-z0-9]{6,32}$")]
FamilyId = Annotated[str, Field(pattern=r"^f_[A-Za-z0-9]{6,32}$")]
MemberId = Annotated[str, Field(pattern=r"^m_[A-Za-z0-9]{6,32}$")]
ConstraintId = Annotated[str, Field(pattern=r"^c_[A-Za-z0-9]{6,32}$")]

TableTag = str
BlueprintContentType = Literal["image/png", "image/jpeg", "image/webp"]
Gender = Literal["male", "female", "other"]
WeddingSide = Literal["bride", "groom"]
ConstraintType = Literal["keep_apart", "feud"]
GuestId = Annotated[str, Field(pattern=r"^g_[A-Za-z0-9]{6,32}$")]
ClusterId = Annotated[str, Field(pattern=r"^c_[A-Za-z0-9]{6,32}$")]
InviteId = Annotated[str, Field(pattern=r"^i_[A-Za-z0-9]{6,32}$")]
DisputeId = Annotated[str, Field(pattern=r"^d_[A-Za-z0-9]{6,32}$")]
GuestName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
GuestNote = Annotated[str, Field(max_length=200)]
GuestSource = Literal["csv", "walkin", "plusone"]
GuestStatus = Literal["invited", "pending", "approved", "rejected"]
InviteStatus = Literal["pending", "accepted", "rejected", "cancelled"]
DisputeStatus = Literal["open", "resolved"]
DisputeResolution = Literal["incumbent", "claimant"]
MAX_NAME_LENGTH = 80
MAX_GUEST_NOTE_LENGTH = 200
MAX_WANTS_TO_SIT_WITH = 10


class Phase(StrEnum):
    DRAFT = "draft"
    COLLECTING = "collecting"
    FROZEN = "frozen"
    PLANNED = "planned"
    PUBLISHED = "published"


MAX_TABLES_PER_EVENT = 300
MAX_MEMBERS_PER_EVENT = 1000
MAX_GUESTS_PER_EVENT = 1000
MAX_CLUSTERS_PER_EVENT = 200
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


class Guest(ContractModel):
    """Stored guest. Public responses must use a redacted view."""

    id: GuestId
    name: GuestName
    age: int = Field(default=35, ge=0, le=120)
    source: Literal["csv", "walkin", "plusone"]
    status: Literal["invited", "pending", "approved", "rejected"]
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    vip_tier: int = Field(default=0, alias="vipTier", ge=0, le=5)
    wheelchair: bool = False
    note: GuestNote = ""
    wants_to_sit_with: list[GuestId] = Field(
        default_factory=list, alias="wantsToSitWith", max_length=10
    )
    phone: str | None = Field(default=None, repr=False)
    pin_hash: str | None = Field(default=None, alias="pinHash", repr=False)
    pin_salt: str | None = Field(default=None, alias="pinSalt", repr=False)
    failed_pin_attempts: int = Field(default=0, alias="failedPinAttempts", ge=0)
    pin_locked_until: dt.datetime | None = Field(default=None, alias="pinLockedUntil")
    claimed_at: dt.datetime | None = Field(default=None, alias="claimedAt")
    cluster_id: str | None = Field(default=None, alias="clusterId")
    cluster_joined_at: dt.datetime | None = Field(default=None, alias="clusterJoinedAt")
    sponsor_id: GuestId | None = Field(default=None, alias="sponsorId")
    created_at: dt.datetime = Field(alias="createdAt")
    updated_at: dt.datetime = Field(alias="updatedAt")


class OrganizerGuest(ContractModel):
    """Organizer-safe guest view excluding PIN credentials."""

    id: GuestId
    name: GuestName
    age: int = Field(ge=0, le=120)
    source: Literal["csv", "walkin", "plusone"]
    status: Literal["invited", "pending", "approved", "rejected"]
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    vip_tier: int = Field(alias="vipTier", ge=0, le=5)
    wheelchair: bool
    note: GuestNote
    phone: str | None = None
    claimed: bool
    claimed_at: dt.datetime | None = Field(default=None, alias="claimedAt")
    cluster_id: str | None = Field(default=None, alias="clusterId")
    sponsor_id: GuestId | None = Field(default=None, alias="sponsorId")
    created_at: dt.datetime = Field(alias="createdAt")
    updated_at: dt.datetime = Field(alias="updatedAt")

    @classmethod
    def from_guest(cls, guest: Guest) -> OrganizerGuest:
        return cls(
            id=guest.id,
            name=guest.name,
            age=guest.age,
            source=guest.source,
            status=guest.status,
            familySide=guest.family_side,
            vipTier=guest.vip_tier,
            wheelchair=guest.wheelchair,
            note=guest.note,
            phone=guest.phone,
            claimed=guest.claimed_at is not None,
            claimedAt=guest.claimed_at,
            clusterId=guest.cluster_id,
            sponsorId=guest.sponsor_id,
            createdAt=guest.created_at,
            updatedAt=guest.updated_at,
        )


class CreateGuestRequest(ContractModel):
    name: GuestName
    age: int = Field(ge=0, le=120)
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    vip_tier: int = Field(default=0, alias="vipTier", ge=0, le=5)
    wheelchair: bool = False


class PatchGuestRequest(ContractModel):
    name: GuestName | None = None
    age: int | None = Field(default=None, ge=0, le=120)
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    vip_tier: int | None = Field(default=None, alias="vipTier", ge=0, le=5)
    wheelchair: bool | None = None

    @model_validator(mode="after")
    def _validate_patch(self) -> PatchGuestRequest:
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        for field_name in ("name", "age", "vip_tier", "wheelchair"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class GuestResponses(ContractModel):
    total: int = Field(ge=0)
    claimed: int = Field(ge=0)
    unclaimed: int = Field(ge=0)
    in_cluster: int = Field(alias="inCluster", ge=0)
    unclustered: int = Field(ge=0)
    pending_queue: int = Field(alias="pendingQueue", ge=0)
    open_disputes: int = Field(alias="openDisputes", ge=0)


class ClusterNeeds(ContractModel):
    wheelchair: bool = False
    elders: bool = False
    kids: bool = False


class Cluster(ContractModel):
    id: str
    name: GuestName
    owner_id: GuestId = Field(alias="ownerId")
    needs: ClusterNeeds = Field(default_factory=ClusterNeeds)
    closed: bool = False
    pinned_table_id: str | None = Field(default=None, alias="pinnedTableId")
    version: int = Field(default=0, ge=0)
    created_at: dt.datetime = Field(alias="createdAt")


class Invite(ContractModel):
    id: str
    cluster_id: str = Field(alias="clusterId")
    inviter_id: GuestId = Field(alias="inviterId")
    invitee_id: GuestId = Field(alias="inviteeId")
    status: Literal["pending", "accepted", "rejected", "cancelled"]
    created_at: dt.datetime = Field(alias="createdAt")
    responded_at: dt.datetime | None = Field(default=None, alias="respondedAt")


class Dispute(ContractModel):
    id: str
    guest_id: GuestId = Field(alias="guestId")
    claimant_phone: str = Field(alias="claimantPhone", repr=False)
    incumbent_phone: str | None = Field(default=None, alias="incumbentPhone", repr=False)
    note: GuestNote = ""
    status: Literal["open", "resolved"] = "open"
    resolution: Literal["incumbent", "claimant"] | None = None
    created_at: dt.datetime = Field(alias="createdAt")
    resolved_at: dt.datetime | None = Field(default=None, alias="resolvedAt")


class CreateDisputeRequest(ContractModel):
    phone: str = Field(min_length=1, max_length=32)
    note: GuestNote = ""


class ResolveDisputeRequest(ContractModel):
    winner: Literal["incumbent", "claimant"]


class OrganizerDispute(ContractModel):
    id: str
    guest_id: GuestId = Field(alias="guestId")
    guest_name: str = Field(alias="guestName")
    incumbent_phone: str | None = Field(default=None, alias="incumbentPhone")
    claimant_phone: str = Field(alias="claimantPhone")
    note: str
    status: Literal["open", "resolved"]
    resolution: Literal["incumbent", "claimant"] | None = None
    created_at: dt.datetime = Field(alias="createdAt")
    resolved_at: dt.datetime | None = Field(default=None, alias="resolvedAt")


class EventRoster(ContractModel):
    """Validated event collections for bulk operations and repository snapshots."""

    guests: list[Guest] = Field(default_factory=list, max_length=MAX_GUESTS_PER_EVENT)
    clusters: list[Cluster] = Field(default_factory=list, max_length=MAX_CLUSTERS_PER_EVENT)

    @model_validator(mode="after")
    def _unique_ids(self) -> EventRoster:
        for collection in (self.guests, self.clusters):
            if len({item.id for item in collection}) != len(collection):
                raise ValueError("Duplicate IDs in event roster.")
        return self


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
        for key in (
            "gender",
            "community",
            "languages",
            "relation",
            "familySide",
            "traits",
            "rsvpNote",
        ):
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
    member_ids: list[GuestId | MemberId] = Field(alias="memberIds", min_length=2, max_length=2)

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
    tags: list[TableTag]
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
    buffer_seats: int = Field(default=0, alias="bufferSeats", ge=0)
    sponsor_limit: int = Field(default=2, alias="sponsorLimit", ge=0)
    max_cluster_size: int = Field(default=12, alias="maxClusterSize", ge=1)
    deadline: dt.datetime | None = None
    phase: Phase = Phase.DRAFT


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


class ChangePhaseRequest(ContractModel):
    action: Literal["open", "freeze", "reopen"]
    deadline: dt.datetime | None = None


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


class ImportCommitRequest(ImportPreviewRequest):
    replace: bool = False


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


class GuestImportRow(ContractModel):
    row: int = Field(ge=1)
    name: GuestName
    age: int = Field(ge=0, le=120)
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    vip_tier: int = Field(default=0, alias="vipTier", ge=0, le=5)
    wheelchair: bool = False


class ImportPreviewResponse(ContractModel):
    """Response for POST /events/{id}/guests/import-preview."""

    rows: list[GuestImportRow] = Field(default_factory=list)
    errors: list[ImportIssue]
    warnings: list[ImportIssue]


class ImportCommitResponse(ContractModel):
    imported: int = Field(ge=0)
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

    member_id: GuestId | MemberId = Field(alias="memberId")
    table_id: TableId = Field(alias="tableId")
    tentative: bool


class PlanStats(ContractModel):
    """Solver statistics for a generated Plan."""

    status: PlanSolveStatus
    objective: float
    solve_ms: int = Field(alias="solveMs", ge=0)
    notes: str
    cluster_splits: list[str] = Field(default_factory=list, alias="clusterSplits")


class Plan(ContractModel):
    """Generated seating plan record (Phase 2)."""

    id: str = Field(min_length=1)
    event_id: EventId = Field(alias="eventId")
    version: int = Field(ge=1)
    based_on_revision: int = Field(alias="basedOnRevision", ge=0)
    stale: bool
    assignments: list[PlanAssignment]
    unseated: list[GuestId | MemberId]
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
    tags: list[TableTag]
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
    buffer_seats: int = Field(default=0, alias="bufferSeats", ge=0)


class ProblemParams(ContractModel):
    """Solver execution parameters."""

    time_limit_sec: int = Field(alias="timeLimitSec", ge=0)
    seed: int


class LegacyProblemInput(ContractModel):
    """Legacy solver input retained until the cluster builder is implemented."""

    families: list[Family]
    constraints: list[Constraint]
    tables: list[ProblemTable] = Field(max_length=MAX_TABLES_PER_EVENT)
    settings: ProblemSettings
    params: ProblemParams


class ProblemGuest(ContractModel):
    id: GuestId
    name: str
    age: int = Field(ge=0, le=120)
    priority: Literal["normal", "low"]
    family_side: WeddingSide | None = Field(alias="familySide")
    vip_tier: int = Field(alias="vipTier", ge=0, le=5)
    wheelchair: bool


class ProblemCluster(ContractModel):
    id: str
    member_ids: list[GuestId] = Field(alias="memberIds")
    needs: ClusterNeeds
    pinned_table_id: TableId | None = Field(alias="pinnedTableId")
    closed: bool


class PinnedAssignment(ContractModel):
    guest_id: GuestId = Field(alias="guestId")
    table_id: TableId = Field(alias="tableId")


class ClusterProblemTable(ContractModel):
    id: TableId
    label: str
    seats: int = Field(ge=1, le=30)
    tags: list[str]
    position: Position | None = None


class ProblemInput(ContractModel):
    """Frozen cluster-based solver hand-off from redesign plan section 7.2."""

    event_id: EventId = Field(alias="eventId")
    revision: int = Field(ge=0)
    version: int = Field(ge=1)
    settings: ProblemSettings
    params: ProblemParams
    tables: list[ClusterProblemTable]
    guests: list[ProblemGuest] = Field(max_length=MAX_GUESTS_PER_EVENT)
    clusters: list[ProblemCluster] = Field(max_length=MAX_CLUSTERS_PER_EVENT)
    constraints: list[Constraint]
    pinned_assignments: list[PinnedAssignment] = Field(
        default_factory=list, alias="pinnedAssignments"
    )
