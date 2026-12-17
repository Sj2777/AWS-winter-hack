"""Domain data models for the Indian Wedding (Shaadi) Seating Optimization System."""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, model_validator


class FamilySide(str, Enum):
    BRIDE = "bride"
    GROOM = "groom"
    MUTUAL = "mutual"
    VIP = "vip"


class AgeGroup(str, Enum):
    INFANT_TODDLER = "infant_toddler"  # 0-4: must sit with mama/guardian
    CHILD = "child"                    # 5-12
    YOUNG_ADULT = "young_adult"        # 13-30
    ADULT = "adult"                    # 31-55
    ELDER = "elder"                    # 56-70
    SENIOR_ELDER = "senior_elder"      # 71+


class Gender(str, Enum):
    FEMALE = "female"
    MALE = "male"
    NON_BINARY = "non_binary"
    UNSPECIFIED = "unspecified"


class MobilityNeed(str, Enum):
    NONE = "none"
    WHEELCHAIR = "wheelchair"
    WALKER = "walker"
    LIMITED_MOBILITY = "limited_mobility"
    PREGNANT = "pregnant"


class SeatFeature(str, Enum):
    WHEELCHAIR_ACCESSIBLE = "wheelchair_accessible"
    EXTRA_LEGROOM = "extra_legroom"
    NEAR_STAGE = "near_stage"
    NEAR_EXIT = "near_exit"
    NEAR_RESTROOM = "near_restroom"
    NEAR_BUFFET = "near_buffet"
    NEAR_AC_VENT = "near_ac_vent"
    NEAR_SPEAKER = "near_speaker"
    HIGH_TRAFFIC = "high_traffic"
    QUIET_ZONE = "quiet_zone"
    RESERVED_FORBIDDEN = "reserved_forbidden"
    HIGH_PRESTIGE = "high_prestige"
    LOW_PRESTIGE = "low_prestige"


class TableShape(str, Enum):
    ROUND = "round"
    RECTANGULAR = "rectangular"
    HEAD_TABLE = "head_table"
    BANQUET_LONG = "banquet_long"


class TableExclusivity(str, Enum):
    OPEN = "open"
    BRIDE_ONLY = "bride_only"
    GROOM_ONLY = "groom_only"
    VIP_ONLY = "vip_only"
    ALL_LADIES = "all_ladies"
    ALL_GENTS = "all_gents"


class RelationshipType(str, Enum):
    SPOUSE = "spouse"
    GUARDIAN_CHILD = "guardian_child"
    COUSIN_GROUP = "cousin_group"
    FRIEND_GROUP = "friend_group"
    DO_NOT_SIT_TOGETHER = "do_not_sit_together"
    MEDICAL_SEPARATION = "medical_separation"
    HIERARCHY_ABOVE = "hierarchy_above"


class RSVPStatus(str, Enum):
    CONFIRMED = "confirmed"
    LATE_RSVP = "late_rsvp"
    CANCELLED = "cancelled"


class Guest(BaseModel):
    """Represents a wedding guest with cultural, social, medical, and practical attributes."""

    id: str
    name: str
    side: FamilySide = FamilySide.MUTUAL
    age_group: AgeGroup = AgeGroup.ADULT
    gender: Gender = Gender.UNSPECIFIED
    mobility: MobilityNeed = MobilityNeed.NONE

    # Cultural & social attributes
    languages: list[str] = Field(default_factory=lambda: ["Hindi", "English"])
    community: Optional[str] = None
    interests: list[str] = Field(default_factory=list)
    family_group_id: Optional[str] = None  # e.g., "Tauji's Family", "Mama's Family"
    family_role: Optional[str] = None      # e.g., "Chacha", "Chachi", "Cousin Brother"

    # Lifestyle & sensitivity
    alcohol_consumer: bool = False
    is_womanizer_risk: bool = False  # Drunk/inappropriate guest: no women within safety radius (even behind chair)
    conservative_elder: bool = False
    medically_vulnerable: bool = False
    is_vip: bool = False
    vip_tier: int = Field(default=0, ge=0, le=5)  # 0=normal, 5=highest VIP

    # Practical preferences
    must_leave_early: bool = False
    prefer_near_stage: bool = False
    prefer_near_buffet: bool = False
    prefer_all_ladies: bool = False
    prefer_all_gents: bool = False

    # Hard locks & guardianship
    locked_table_id: Optional[str] = None
    locked_seat_id: Optional[str] = None
    guardian_id: Optional[str] = None  # Required for INFANT_TODDLER ("mama" or guardian)

    # Dynamic RSVP tracking
    rsvp_status: RSVPStatus = RSVPStatus.CONFIRMED
    plus_one_of: Optional[str] = None
    notes: str = ""

    @model_validator(mode="after")
    def validate_toddler_has_guardian(self) -> "Guest":
        if self.age_group == AgeGroup.INFANT_TODDLER and not self.guardian_id and not self.locked_seat_id:
            # Allow creation if a GUARDIAN_CHILD relationship is provided separately,
            # but flag if neither exists during solver validation.
            pass
        return self


class Relationship(BaseModel):
    """Directed or undirected relationship between two guests."""

    guest_a: str
    guest_b: str
    rel_type: RelationshipType
    weight: int = Field(default=10, ge=0, le=1000)
    prefer_together: bool = True  # For SPOUSE: False if conservative/separate preference
    min_table_distance: float = 0.0  # For DO_NOT_SIT_TOGETHER / MEDICAL_SEPARATION (meters)
    notes: str = ""


class Seat(BaseModel):
    """Physical seat at a table with coordinates and environmental features."""

    id: str
    table_id: str
    seat_index: int = Field(ge=0)
    x: float
    y: float
    features: set[SeatFeature] = Field(default_factory=set)
    prestige_score: int = Field(default=5, ge=0, le=10)
    is_forbidden: bool = False


class Table(BaseModel):
    """A banquet table with shape, capacity, exclusivity, and zone scores."""

    id: str
    name: str
    shape: TableShape = TableShape.ROUND
    capacity: int = Field(gt=0)
    center_x: float = 0.0
    center_y: float = 0.0
    exclusivity: TableExclusivity = TableExclusivity.OPEN
    prestige_score: int = Field(default=5, ge=0, le=10)

    # Precomputed or manual zone scores (0=worst, 10=best)
    near_stage_score: int = Field(default=5, ge=0, le=10)
    near_exit_score: int = Field(default=5, ge=0, le=10)
    near_restroom_score: int = Field(default=5, ge=0, le=10)
    near_buffet_score: int = Field(default=5, ge=0, le=10)
    quiet_score: int = Field(default=5, ge=0, le=10)

    seats: list[Seat] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_seats_count(self) -> "Table":
        if self.seats and len(self.seats) > self.capacity:
            raise ValueError(f"Table {self.id} has {len(self.seats)} seats exceeding capacity {self.capacity}")
        return self


class VenueLayout(BaseModel):
    """Complete venue geometry including tables and environmental landmarks."""

    name: str = "Grand Shaadi Mandap & Banquet"
    tables: list[Table]
    stage_pos: tuple[float, float] = (0.0, 20.0)
    buffet_pos: tuple[float, float] = (20.0, 0.0)
    exit_positions: list[tuple[float, float]] = Field(default_factory=lambda: [(-20.0, -20.0)])
    restroom_positions: list[tuple[float, float]] = Field(default_factory=lambda: [(20.0, -20.0)])
    speaker_positions: list[tuple[float, float]] = Field(default_factory=lambda: [(-5.0, 18.0), (5.0, 18.0)])
    ac_vent_positions: list[tuple[float, float]] = Field(default_factory=list)


class OptimizationWeights(BaseModel):
    """Planner-configurable weights for soft preferences (higher = more important)."""

    spouse_together: int = 120
    spouse_apart_when_requested: int = 80
    family_cluster: int = 75
    cousin_cluster: int = 60
    friend_cluster: int = 50
    same_language: int = 20
    same_community: int = 15
    common_interest: int = 10
    elder_quiet_and_warm: int = 70
    elder_near_restroom: int = 45
    early_leaver_near_exit: int = 65
    stage_proximity: int = 40
    buffet_proximity: int = 25
    vip_prestige: int = 85
    hierarchy_respect: int = 75
    alcohol_vs_conservative: int = 90
    medically_vulnerable_buffer: int = 80
    gender_table_preference: int = 60
    age_balance_penalty: int = 35
    adjacent_seat_bonus: int = 30
    stability_anchor_bonus: int = 50  # Bonus for keeping guest at previous table during re-opt


class SeatingSolution(BaseModel):
    """Output of the seating optimization engine."""

    status: str  # OPTIMAL, FEASIBLE, INFEASIBLE, MODEL_INVALID
    solve_time_sec: float
    objective_value: float
    seat_assignments: dict[str, str] = Field(default_factory=dict)   # guest_id -> seat_id
    table_assignments: dict[str, str] = Field(default_factory=dict)  # guest_id -> table_id
    objective_breakdown: dict[str, float] = Field(default_factory=dict)
    moved_guests: list[str] = Field(default_factory=list)
    diagnostic_conflicts: list[str] = Field(default_factory=list)
