"""Public attendee service: venue halls, timetable, and seat lookup."""

from __future__ import annotations

import math
from urllib.parse import quote

from app.domain.models import Event, Family, Member, Table, TableTag
from app.domain.public_models import (
    AttendeeSeatAssignment,
    EventScheduleItem,
    GuestDirectoryEntry,
    PublicEventOverview,
    PublicHallTable,
    PublicPosition,
    TablemateEntry,
    VenueHall,
)
from app.errors import NotFoundError
from app.repo.base import EventRepository
from app.storage.base import BlueprintStorage


def _make_hall_svg_data_url(title: str, subtitle: str, accent: str, landmark: str) -> str:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 720" width="1200" height="720">'
        '<rect width="1200" height="720" fill="#faf7f2"/>'
        '<rect x="36" y="36" width="1128" height="648" rx="20" fill="#fffdf9" '
        'stroke="#d6cfc4" stroke-width="4"/>'
        f'<rect x="390" y="42" width="420" height="74" rx="10" fill="{accent}" '
        f'opacity="0.18" stroke="{accent}" stroke-width="2"/>'
        f'<text x="600" y="87" text-anchor="middle" font-family="sans-serif" font-size="22" '
        f'font-weight="bold" fill="#292524">{landmark}</text>'
        '<rect x="56" y="180" width="48" height="330" rx="8" fill="#fef3c7" '
        'stroke="#d97706" stroke-width="2"/>'
        '<text x="80" y="345" text-anchor="middle" transform="rotate(-90 80 345)" '
        'font-family="sans-serif" font-size="15" font-weight="bold" fill="#92400e">'
        "WARM HEATERS</text>"
        '<rect x="1096" y="180" width="48" height="330" rx="8" fill="#e0f2fe" '
        'stroke="#0284c7" stroke-width="2"/>'
        '<text x="1120" y="345" text-anchor="middle" transform="rotate(90 1120 345)" '
        'font-family="sans-serif" font-size="15" font-weight="bold" fill="#075985">'
        "STEP-FREE AISLE</text>"
        f'<text x="600" y="655" text-anchor="middle" font-family="sans-serif" font-size="18" '
        f'fill="#78716c">{title} — {subtitle}</text>'
        "</svg>"
    )
    return f"data:image/svg+xml;utf8,{quote(svg)}"


def _wedding_table_position(index: int, count: int) -> PublicPosition:
    columns = [405, 519, 634, 907, 1022, 1134]
    rows = max(4, math.ceil(count / len(columns)))
    return PublicPosition(
        x=columns[index % len(columns)] / 1536,
        y=(369 + (index // len(columns)) * (322 / (rows - 1))) / 1024,
    )


def _with_default_positions(
    tables: list[Table], *, wedding_layout: bool = False
) -> list[PublicHallTable]:
    cols = max(2, min(4, math.ceil(math.sqrt(max(len(tables), 1)))))
    result: list[PublicHallTable] = []
    for index, table in enumerate(tables):
        row = index // cols
        col = index % cols
        default_pos = (
            _wedding_table_position(index, len(tables))
            if wedding_layout
            else PublicPosition(
                x=min(0.82, max(0.18, 0.22 + (col / max(cols - 1, 1)) * 0.56)),
                y=min(0.75, max(0.25, 0.28 + row * 0.22)),
            )
        )
        pos = (
            PublicPosition(x=table.position.x, y=table.position.y)
            if table.position is not None
            else default_pos
        )
        result.append(
            PublicHallTable(
                id=table.id,
                label=table.label,
                seats=table.seats,
                tags=list(table.tags),
                position=pos,
            )
        )
    return result


def _build_default_tables_for_hall(
    prefix: str, count: int, *, wedding_layout: bool = False
) -> list[PublicHallTable]:
    coords = [
        PublicPosition(x=0.28, y=0.34),
        PublicPosition(x=0.50, y=0.34),
        PublicPosition(x=0.72, y=0.34),
        PublicPosition(x=0.28, y=0.62),
        PublicPosition(x=0.50, y=0.62),
        PublicPosition(x=0.72, y=0.62),
    ]
    tables: list[PublicHallTable] = []
    for i in range(count):
        tags: list[TableTag] = ["warm"] if i == 0 else ["accessible"] if i == 1 else []
        tables.append(
            PublicHallTable(
                id=f"{prefix}_t{i + 1}",
                label=f"Table {i + 1}",
                seats=10,
                tags=tags,
                position=(
                    _wedding_table_position(i, count) if wedding_layout else coords[i % len(coords)]
                ),
            )
        )
    return tables


def build_venue_halls(
    event: Event,
    blueprint_storage: BlueprintStorage,
) -> list[VenueHall]:
    """Build the 3 venue halls for an event, using its saved tables and blueprint if present."""
    wedding_tables = (
        _with_default_positions(event.tables, wedding_layout=event.blueprint is None)
        if event.tables
        else _build_default_tables_for_hall("wed", 6, wedding_layout=event.blueprint is None)
    )

    wedding_blueprint_url = (
        blueprint_storage.create_signed_get(event.blueprint.key)
        if event.blueprint is not None
        else "/wedding-hall.svg"
    )

    return [
        VenueHall(
            id="hall_sangeet",
            name="Garden Lawn",
            purpose="Sangeet & Mehendi",
            floor="West Wing · Ground Level",
            directionsFromEntrance=(
                "From the Main Foyer, turn left through the marigold archway into the West Garden Lawn."
            ),
            entrancePoint=PublicPosition(x=0.14, y=0.86),
            blueprintUrl=_make_hall_svg_data_url(
                "Garden Lawn",
                "Sangeet & Musical Evening",
                "#d97706",
                "SANGEET STAGE & DANCE FLOOR",
            ),
            tables=_build_default_tables_for_hall("san", 6),
        ),
        VenueHall(
            id="hall_wedding",
            name="Grand Mandap Hall",
            purpose="Wedding Ceremony",
            floor="Central Atrium · Level 1",
            directionsFromEntrance=(
                "Walk straight through the Main Foyer and take the central staircase or lift up to Level 1."
            ),
            entrancePoint=PublicPosition(x=0.50, y=0.90),
            blueprintUrl=wedding_blueprint_url,
            tables=wedding_tables,
        ),
        VenueHall(
            id="hall_dinner",
            name="Royal Banquet Hall",
            purpose="Winter Dinner",
            floor="East Pavilion · Ground Level",
            directionsFromEntrance=(
                "From the Main Foyer, follow the warm lantern corridor to the right into the East Pavilion."
            ),
            entrancePoint=PublicPosition(x=0.86, y=0.86),
            blueprintUrl=_make_hall_svg_data_url(
                "Royal Banquet Hall",
                "Grand Winter Dinner",
                "#0284c7",
                "LIVE BUFFET & DESSERT PAVILION",
            ),
            tables=_build_default_tables_for_hall("din", 6),
        ),
    ]


def build_schedule() -> list[EventScheduleItem]:
    """Build the chronological event timetable with the active ceremony highlighted."""
    return [
        EventScheduleItem(
            id="sch_chai",
            title="Welcome Chai & Mehendi",
            timeRange="11:30 AM – 2:00 PM",
            hallId="hall_sangeet",
            description="Warm kahwa, winter snacks, and mehendi artists on the Garden Lawn.",
            status="completed",
        ),
        EventScheduleItem(
            id="sch_sangeet",
            title="Sangeet & Family Performances",
            timeRange="4:30 PM – 6:45 PM",
            hallId="hall_sangeet",
            description="Family dances and live folk music under the heated garden canopy.",
            status="completed",
        ),
        EventScheduleItem(
            id="sch_wedding",
            title="Baraat & Wedding Ceremony",
            timeRange="7:00 PM – 9:30 PM",
            hallId="hall_wedding",
            description="Varmala and pheras in the Grand Mandap Hall. Elders seated near heaters.",
            status="live",
        ),
        EventScheduleItem(
            id="sch_dinner",
            title="Grand Winter Dinner",
            timeRange="9:30 PM – 11:30 PM",
            hallId="hall_dinner",
            description="Sit-down family dinner with hot winter delicacies in the Royal Banquet Hall.",
            status="upcoming",
        ),
    ]


def get_public_event_overview(
    repo: EventRepository,
    blueprint_storage: BlueprintStorage,
    event_id: str,
) -> PublicEventOverview:
    """Return the public attendee overview (halls, timetable, guest directory) for an event."""
    stored = repo.get(event_id)
    if stored is None:
        raise NotFoundError("Event not found.")

    event = stored.event
    halls = build_venue_halls(event, blueprint_storage)
    schedule = build_schedule()
    guest_directory = [
        GuestDirectoryEntry(
            memberId=member.id,
            name=member.name,
            familyName=family.name,
        )
        for family in event.families
        for member in family.members
    ]

    return PublicEventOverview(
        eventId=event.id,
        eventName=event.name,
        eventDate=event.date,
        venueName="The Heritage Palace & Gardens",
        halls=halls,
        schedule=schedule,
        guestDirectory=guest_directory,
    )


def lookup_guest_seat(
    repo: EventRepository,
    blueprint_storage: BlueprintStorage,
    event_id: str,
    member_id: str,
    hall_id: str = "hall_wedding",
    *,
    senior_age: int = 60,
) -> AttendeeSeatAssignment:
    """Resolve a guest's table, seat number, tablemates, and walking directions."""
    stored = repo.get(event_id)
    if stored is None:
        raise NotFoundError("Event not found.")

    event = stored.event
    halls = build_venue_halls(event, blueprint_storage)
    hall = next((h for h in halls if h.id == hall_id), None) or halls[1]

    target_family: Family | None = None
    target_member: Member | None = None
    for family in event.families:
        for member in family.members:
            if member.id == member_id:
                target_family = family
                target_member = member
                break
        if target_member is not None:
            break

    if target_family is None or target_member is None or not hall.tables:
        raise NotFoundError("Guest assignment not found.")

    table_assignments: dict[str, list[tuple[str, str, str]]] = {t.id: [] for t in hall.tables}
    warm_tables = [t for t in hall.tables if "warm" in t.tags]
    acc_tables = [t for t in hall.tables if "accessible" in t.tags]

    for fam_idx, fam in enumerate(event.families):
        needs_acc = any(m.wheelchair for m in fam.members)
        has_senior = any(m.age >= senior_age for m in fam.members)

        if needs_acc and acc_tables:
            chosen = acc_tables[fam_idx % len(acc_tables)]
        elif has_senior and warm_tables:
            chosen = warm_tables[fam_idx % len(warm_tables)]
        else:
            chosen = hall.tables[fam_idx % len(hall.tables)]

        bucket = table_assignments[chosen.id]
        for m in fam.members:
            bucket.append((m.id, m.name, fam.name))

    assigned_table = hall.tables[0]
    assigned_list: list[tuple[str, str, str]] = []
    for table in hall.tables:
        members_at_table = table_assignments[table.id]
        if any(mid == member_id for mid, _, _ in members_at_table):
            assigned_table = table
            assigned_list = members_at_table
            break

    seat_idx = next(
        (idx for idx, (mid, _, _) in enumerate(assigned_list) if mid == member_id),
        0,
    )
    seat_number = (seat_idx % assigned_table.seats) + 1

    if assigned_table.position.x < 0.4:
        zone_hint = "to the left side of the hall"
    elif assigned_table.position.x > 0.6:
        zone_hint = "to the right side of the hall"
    else:
        zone_hint = "towards the centre aisle"

    depth_hint = (
        "near the front stage"
        if assigned_table.position.y < 0.45
        else "in the middle-back seating zone"
    )

    navigation_steps = [
        hall.directions_from_entrance,
        f"Enter {hall.name} ({hall.floor}) from the main marked entrance.",
        f"Walk {zone_hint}, {depth_hint} to reach {assigned_table.label} (Seat {seat_number}).",
    ]

    tablemates = [
        TablemateEntry(
            memberId=mid,
            name=name,
            familyName=fam_name,
            seatNumber=(idx % assigned_table.seats) + 1,
        )
        for idx, (mid, name, fam_name) in enumerate(assigned_list)
    ]

    return AttendeeSeatAssignment(
        memberId=target_member.id,
        memberName=target_member.name,
        familyId=target_family.id,
        familyName=target_family.name,
        age=target_member.age,
        uncertain=target_member.uncertain,
        wheelchair=target_member.wheelchair,
        hallId=hall.id,
        tableId=assigned_table.id,
        tableLabel=assigned_table.label,
        seatNumber=seat_number,
        tableSeats=assigned_table.seats,
        tableTags=list(assigned_table.tags),
        tablemates=tablemates,
        navigationSteps=navigation_steps,
    )
