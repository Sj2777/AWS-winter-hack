"""Pydantic models for public QR/code attendee dashboard endpoints."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field

from app.domain.models import (
    ClusterNeeds,
    ContractModel,
    EventId,
    FamilyId,
    Guest,
    GuestId,
    GuestName,
    GuestNote,
    MemberId,
    Phase,
    Table,
    TableId,
    TableTag,
    WeddingSide,
)


class PublicGuest(ContractModel):
    """Explicit allowlist for guest responses, including organiser-facing guest lists."""

    id: GuestId
    name: GuestName
    age: int = Field(ge=0, le=120)
    source: Literal["csv", "walkin", "plusone"]
    status: Literal["invited", "pending", "approved", "rejected"]
    family_side: WeddingSide | None = Field(alias="familySide")
    vip_tier: int = Field(alias="vipTier", ge=0, le=5)
    wheelchair: bool
    note: GuestNote
    wants_to_sit_with: list[GuestId] = Field(alias="wantsToSitWith", max_length=10)
    claimed_at: dt.datetime | None = Field(alias="claimedAt")
    cluster_id: str | None = Field(alias="clusterId")
    cluster_joined_at: dt.datetime | None = Field(alias="clusterJoinedAt")
    sponsor_id: GuestId | None = Field(alias="sponsorId")
    created_at: dt.datetime = Field(alias="createdAt")
    updated_at: dt.datetime = Field(alias="updatedAt")

    @classmethod
    def from_guest(cls, guest: Guest) -> PublicGuest:
        return cls.model_validate({name: getattr(guest, name) for name in cls.model_fields})


class PublicDirectoryEntry(ContractModel):
    guest_id: GuestId = Field(alias="guestId")
    name: GuestName
    age: int = Field(ge=0, le=120)
    claimed: bool

    @classmethod
    def from_guest(cls, guest: Guest) -> PublicDirectoryEntry:
        if guest.status not in {"invited", "approved"}:
            raise ValueError("Pending and rejected guests are not in the public directory.")
        return cls(
            guestId=guest.id, name=guest.name, age=guest.age, claimed=guest.claimed_at is not None
        )


class PublicClusterMember(ContractModel):
    id: GuestId
    name: GuestName
    age: int = Field(ge=0, le=120)
    wheelchair: bool
    claimed: bool

    @classmethod
    def from_guest(cls, guest: Guest) -> PublicClusterMember:
        return cls(
            id=guest.id,
            name=guest.name,
            age=guest.age,
            wheelchair=guest.wheelchair,
            claimed=guest.claimed_at is not None,
        )


class PublicClusterWithMembers(ContractModel):
    id: str
    name: GuestName
    owner_id: GuestId = Field(alias="ownerId")
    needs: ClusterNeeds
    closed: bool
    pinned_table_id: TableId | None = Field(alias="pinnedTableId")
    version: int = Field(ge=0)
    created_at: dt.datetime = Field(alias="createdAt")
    members: list[PublicClusterMember]


class PublicInvite(ContractModel):
    id: str
    cluster_id: str = Field(alias="clusterId")
    inviter_id: GuestId = Field(alias="inviterId")
    invitee_id: GuestId = Field(alias="inviteeId")
    status: Literal["pending", "accepted", "rejected", "cancelled"]
    created_at: dt.datetime = Field(alias="createdAt")
    responded_at: dt.datetime | None = Field(alias="respondedAt")


class GuestMeResponse(ContractModel):
    guest: PublicGuest
    cluster: PublicClusterWithMembers | None
    incoming_invites: list[PublicInvite] = Field(alias="incomingInvites")
    outgoing_invites: list[PublicInvite] = Field(alias="outgoingInvites")


class ClaimResponse(ContractModel):
    guest_token: str = Field(alias="guestToken", min_length=1, repr=False)
    pin: str = Field(pattern=r"^[0-9]{4}$", repr=False)


class LoginResponse(ContractModel):
    guest_token: str = Field(alias="guestToken", min_length=1, repr=False)


class PublicOverview(ContractModel):
    event_id: EventId = Field(alias="eventId")
    event_name: GuestName = Field(alias="eventName")
    event_date: dt.date | None = Field(alias="eventDate")
    phase: Phase
    deadline: dt.datetime | None
    sponsor_limit: int = Field(alias="sponsorLimit", ge=0)
    max_cluster_size: int = Field(alias="maxClusterSize", ge=1)
    blueprint_url: str | None = Field(alias="blueprintUrl")
    tables: list[Table]
    directory: list[PublicDirectoryEntry]


class DisputeCreated(ContractModel):
    id: str
    status: Literal["open"]


class PublicSeatmate(ContractModel):
    name: GuestName


class SeatView(ContractModel):
    status: Literal["seated", "unseated", "rejected"]
    table_id: TableId | None = Field(default=None, alias="tableId")
    table_label: str | None = Field(default=None, alias="tableLabel")
    tablemates: list[PublicSeatmate] | None = None


ScheduleItemStatus = Literal["completed", "live", "upcoming"]


class PublicPosition(ContractModel):
    """Normalised (0..1) coordinates inside a hall floor plan."""

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)


class PublicHallTable(ContractModel):
    """Table layout entry rendered on a hall map for attendees."""

    id: str
    label: str
    seats: int = Field(ge=1)
    tags: list[TableTag]
    position: PublicPosition


class VenueHall(ContractModel):
    """A hall or lawn inside the event venue building."""

    id: str
    name: str
    purpose: str
    floor: str
    directions_from_entrance: str = Field(alias="directionsFromEntrance")
    entrance_point: PublicPosition = Field(alias="entrancePoint")
    blueprint_url: str = Field(alias="blueprintUrl")
    tables: list[PublicHallTable]


class EventScheduleItem(ContractModel):
    """A timetable entry for an event phase."""

    id: str
    title: str
    time_range: str = Field(alias="timeRange")
    hall_id: str = Field(alias="hallId")
    description: str
    status: ScheduleItemStatus


class GuestDirectoryEntry(ContractModel):
    """Public guest directory entry used for name lookup."""

    member_id: MemberId = Field(alias="memberId")
    name: str
    family_name: str = Field(alias="familyName")


class PublicEventOverview(ContractModel):
    """Response for GET /api/v1/public/events/{event_id}."""

    event_id: EventId = Field(alias="eventId")
    event_name: str = Field(alias="eventName")
    event_date: dt.date | None = Field(alias="eventDate")
    venue_name: str = Field(alias="venueName")
    halls: list[VenueHall]
    schedule: list[EventScheduleItem]
    guest_directory: list[GuestDirectoryEntry] = Field(alias="guestDirectory")


class TablemateEntry(ContractModel):
    """A guest seated at the same table."""

    member_id: MemberId = Field(alias="memberId")
    name: str
    family_name: str = Field(alias="familyName")
    seat_number: int = Field(alias="seatNumber", ge=1)


class AttendeeSeatAssignment(ContractModel):
    """Response for GET /api/v1/public/events/{event_id}/seat."""

    member_id: MemberId = Field(alias="memberId")
    member_name: str = Field(alias="memberName")
    family_id: FamilyId = Field(alias="familyId")
    family_name: str = Field(alias="familyName")
    age: int = Field(ge=0, le=120)
    uncertain: bool
    wheelchair: bool
    hall_id: str = Field(alias="hallId")
    table_id: str = Field(alias="tableId")
    table_label: str = Field(alias="tableLabel")
    seat_number: int = Field(alias="seatNumber", ge=1)
    table_seats: int = Field(alias="tableSeats", ge=1)
    table_tags: list[TableTag] = Field(alias="tableTags")
    tablemates: list[TablemateEntry]
    navigation_steps: list[str] = Field(alias="navigationSteps")
