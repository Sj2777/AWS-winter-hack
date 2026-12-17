"""Pydantic models for public QR/code attendee dashboard endpoints."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field

from app.domain.models import ContractModel, EventId, FamilyId, MemberId, TableTag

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
