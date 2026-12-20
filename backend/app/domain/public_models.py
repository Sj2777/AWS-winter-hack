"""Pydantic models for public QR/code attendee dashboard endpoints."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field

from app.domain.models import (
    MAX_GUEST_NOTE_LENGTH,
    MAX_NAME_LENGTH,
    MAX_WANTS_TO_SIT_WITH,
    Cluster,
    ClusterId,
    ClusterNeeds,
    ContractModel,
    Dispute,
    DisputeId,
    DisputeResolution,
    DisputeStatus,
    EventId,
    FamilyId,
    Guest,
    GuestId,
    GuestSource,
    GuestStatus,
    Invite,
    InviteId,
    InviteStatus,
    MemberId,
    TableId,
    TableTag,
    WeddingSide,
)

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
    phase: str = "draft"
    deadline: dt.datetime | None = None
    sponsor_limit: int = Field(default=2, alias="sponsorLimit")
    max_cluster_size: int = Field(default=12, alias="maxClusterSize")
    blueprint_url: str | None = Field(default=None, alias="blueprintUrl")
    directory: list[dict[str, object]] = Field(default_factory=list)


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


class PublicDirectoryGuest(ContractModel):
    """Public directory entry for an invited or approved guest (no private fields)."""

    guest_id: GuestId = Field(alias="guestId")
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    age: int = Field(ge=0, le=120)
    claimed: bool

    @classmethod
    def from_guest(cls, guest: Guest) -> PublicDirectoryGuest:
        return cls(
            guestId=guest.id,
            name=guest.name,
            age=guest.age,
            claimed=guest.claimed_at is not None,
        )


class PublicGuest(ContractModel):
    """Public-safe guest representation excluding phone, PIN hashes, salt, and lock state."""

    id: GuestId
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    age: int = Field(ge=0, le=120)
    source: GuestSource
    status: GuestStatus
    family_side: WeddingSide | None = Field(default=None, alias="familySide")
    vip_tier: int = Field(default=0, alias="vipTier", ge=0, le=5)
    wheelchair: bool = False
    note: str = Field(default="", max_length=MAX_GUEST_NOTE_LENGTH)
    wants_to_sit_with: list[GuestId] = Field(
        default_factory=list,
        alias="wantsToSitWith",
        max_length=MAX_WANTS_TO_SIT_WITH,
    )
    claimed: bool
    claimed_at: dt.datetime | None = Field(default=None, alias="claimedAt")
    cluster_id: ClusterId | None = Field(default=None, alias="clusterId")
    cluster_joined_at: dt.datetime | None = Field(default=None, alias="clusterJoinedAt")
    sponsor_id: GuestId | None = Field(default=None, alias="sponsorId")
    created_at: dt.datetime = Field(alias="createdAt")
    updated_at: dt.datetime = Field(alias="updatedAt")

    @classmethod
    def from_guest(cls, guest: Guest) -> PublicGuest:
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
            wantsToSitWith=list(guest.wants_to_sit_with),
            claimed=guest.claimed_at is not None,
            claimedAt=guest.claimed_at,
            clusterId=guest.cluster_id,
            clusterJoinedAt=guest.cluster_joined_at,
            sponsorId=guest.sponsor_id,
            createdAt=guest.created_at,
            updatedAt=guest.updated_at,
        )


class PublicClusterMember(ContractModel):
    """Public-safe cluster member summary (no private fields)."""

    id: GuestId
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    age: int = Field(ge=0, le=120)
    wheelchair: bool = False
    claimed: bool
    cluster_joined_at: dt.datetime | None = Field(default=None, alias="clusterJoinedAt")

    @classmethod
    def from_guest(cls, guest: Guest) -> PublicClusterMember:
        return cls(
            id=guest.id,
            name=guest.name,
            age=guest.age,
            wheelchair=guest.wheelchair,
            claimed=guest.claimed_at is not None,
            clusterJoinedAt=guest.cluster_joined_at,
        )


class PublicCluster(ContractModel):
    """Public-safe cluster view with member summaries."""

    id: ClusterId
    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    owner_id: GuestId = Field(alias="ownerId")
    needs: ClusterNeeds = Field(default_factory=ClusterNeeds)
    closed: bool = False
    pinned_table_id: TableId | None = Field(default=None, alias="pinnedTableId")
    version: int = Field(ge=0)
    members: list[PublicClusterMember] = Field(default_factory=list)
    created_at: dt.datetime = Field(alias="createdAt")

    @classmethod
    def from_cluster(
        cls,
        cluster: Cluster,
        members: list[Guest] | None = None,
    ) -> PublicCluster:
        return cls(
            id=cluster.id,
            name=cluster.name,
            ownerId=cluster.owner_id,
            needs=cluster.needs,
            closed=cluster.closed,
            pinnedTableId=cluster.pinned_table_id,
            version=cluster.version,
            members=[PublicClusterMember.from_guest(m) for m in (members or [])],
            createdAt=cluster.created_at,
        )


class PublicInvite(ContractModel):
    """Public-safe invite representation."""

    id: InviteId
    cluster_id: ClusterId = Field(alias="clusterId")
    inviter_id: GuestId = Field(alias="inviterId")
    invitee_id: GuestId = Field(alias="inviteeId")
    status: InviteStatus
    created_at: dt.datetime = Field(alias="createdAt")
    responded_at: dt.datetime | None = Field(default=None, alias="respondedAt")

    @classmethod
    def from_invite(cls, invite: Invite) -> PublicInvite:
        return cls(
            id=invite.id,
            clusterId=invite.cluster_id,
            inviterId=invite.inviter_id,
            inviteeId=invite.invitee_id,
            status=invite.status,
            createdAt=invite.created_at,
            respondedAt=invite.responded_at,
        )


class PublicDisputeReceipt(ContractModel):
    """Public-safe dispute receipt that never leaks phone numbers."""

    id: DisputeId
    guest_id: GuestId = Field(alias="guestId")
    status: DisputeStatus
    resolution: DisputeResolution | None = None
    created_at: dt.datetime = Field(alias="createdAt")
    resolved_at: dt.datetime | None = Field(default=None, alias="resolvedAt")

    @classmethod
    def from_dispute(cls, dispute: Dispute) -> PublicDisputeReceipt:
        return cls(
            id=dispute.id,
            guestId=dispute.guest_id,
            status=dispute.status,
            resolution=dispute.resolution,
            createdAt=dispute.created_at,
            resolvedAt=dispute.resolved_at,
        )


class PublicMeResponse(ContractModel):
    """Response payload for GET /api/v1/public/events/{eventId}/me."""

    guest: PublicGuest
    cluster: PublicCluster | None = None
    incoming_invites: list[PublicInvite] = Field(default_factory=list, alias="incomingInvites")
    outgoing_invites: list[PublicInvite] = Field(default_factory=list, alias="outgoingInvites")
    plus_ones: list[PublicGuest] = Field(default_factory=list, alias="plusOnes")
