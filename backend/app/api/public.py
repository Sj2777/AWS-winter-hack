"""Public unauthenticated attendee endpoints for QR check-in and seat navigation."""

from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, Query, Request

from app.api.events import EventIdPath, EventRepoDep
from app.domain.models import Event, Plan
from app.errors import NotFoundError

router = APIRouter(prefix="/public/events", tags=["public"])


def _svg_data_url(title: str, subtitle: str, accent: str, landmark: str) -> str:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">'
        '<rect width="800" height="500" fill="#faf7f2"/>'
        '<rect x="24" y="24" width="752" height="452" rx="20" fill="#fffdf9" stroke="#d6d3d1" stroke-width="3"/>'
        f'<rect x="44" y="44" width="712" height="54" rx="12" fill="{accent}" opacity="0.12"/>'
        f'<text x="400" y="78" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="bold" fill="{accent}">{title}</text>'
        f'<text x="400" y="122" text-anchor="middle" font-family="sans-serif" font-size="14" fill="#57534e">{subtitle}</text>'
        '<rect x="260" y="410" width="280" height="46" rx="10" fill="#f5f5f4" stroke="#a8a29e" stroke-width="2"/>'
        '<text x="400" y="439" text-anchor="middle" font-family="sans-serif" font-size="15" font-weight="bold" fill="#292524">MAIN ENTRANCE</text>'
        '<rect x="52" y="150" width="52" height="230" rx="8" fill="#fef3c7" stroke="#d97706" stroke-width="2"/>'
        '<text x="78" y="265" text-anchor="middle" transform="rotate(-90 78 265)" font-family="sans-serif" font-size="13" font-weight="bold" fill="#92400e">WARM HEATERS</text>'
        '<rect x="640" y="150" width="110" height="230" rx="12" fill="#fce7f3" stroke="#9d174d" stroke-width="2"/>'
        f'<text x="695" y="265" text-anchor="middle" transform="rotate(90 695 265)" font-family="sans-serif" font-size="14" font-weight="bold" fill="#831843">{landmark}</text>'
        "</svg>"
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def _default_table_position(index: int, total: int) -> dict[str, float]:
    cols = max(2, min(4, total))
    row = index // cols
    col = index % cols
    rows = max(1, (total + cols - 1) // cols)
    x = 0.24 + (col / max(1, cols - 1)) * 0.44 if cols > 1 else 0.45
    y = 0.34 + (row / max(1, rows - 1)) * 0.34 if rows > 1 else 0.48
    return {"x": round(x, 3), "y": round(y, 3)}


def _build_halls(event: Event) -> list[dict[str, Any]]:
    wedding_tables = [
        {
            "id": t.id,
            "label": t.label,
            "seats": t.seats,
            "tags": list(t.tags),
            "position": (
                {"x": t.position.x, "y": t.position.y}
                if t.position is not None
                else _default_table_position(idx, len(event.tables))
            ),
        }
        for idx, t in enumerate(event.tables)
    ]

    if not wedding_tables:
        wedding_tables = [
            {
                "id": "t_wed_1",
                "label": "Table 1",
                "seats": 8,
                "tags": ["warm"],
                "position": {"x": 0.3, "y": 0.42},
            },
            {
                "id": "t_wed_2",
                "label": "Table 2",
                "seats": 8,
                "tags": ["accessible"],
                "position": {"x": 0.56, "y": 0.42},
            },
        ]

    return [
        {
            "id": "hall_haldi",
            "name": "Mehendi & Haldi Lawn",
            "purpose": "Pre-Wedding Rituals",
            "floor": "Garden Courtyard · Ground Level",
            "blueprintUrl": _svg_data_url(
                "Mehendi & Haldi Lawn",
                "Open-air floral pavilion with heated canopies",
                "#b45309",
                "STAGE & DHOL",
            ),
            "entrancePoint": {"x": 0.5, "y": 0.88},
            "walkingHint": "Walk straight from the Main Gate past the marigold arch.",
            "tables": [
                {
                    "id": "t_haldi_1",
                    "label": "Marigold 1",
                    "seats": 8,
                    "tags": ["warm"],
                    "position": {"x": 0.28, "y": 0.38},
                },
                {
                    "id": "t_haldi_2",
                    "label": "Marigold 2",
                    "seats": 8,
                    "tags": ["accessible"],
                    "position": {"x": 0.56, "y": 0.38},
                },
            ],
        },
        {
            "id": "hall_wedding",
            "name": "Grand Mandap Hall",
            "purpose": "Main Wedding Ceremony",
            "floor": "Main Ballroom · Ground Level",
            "blueprintUrl": _svg_data_url(
                "Grand Mandap Hall",
                "Main wedding seating with heated perimeter",
                "#781931",
                "MANDAP STAGE",
            ),
            "entrancePoint": {"x": 0.5, "y": 0.88},
            "walkingHint": "Enter through the Grand Foyer doors directly ahead.",
            "tables": wedding_tables,
        },
        {
            "id": "hall_dining",
            "name": "Royal Banquet Hall",
            "purpose": "Wedding Feast & Reception",
            "floor": "East Pavilion · Ground Level",
            "blueprintUrl": _svg_data_url(
                "Royal Banquet Hall",
                "Step-free dining pavilion with warm corner tables",
                "#065f46",
                "DINING BUFFET",
            ),
            "entrancePoint": {"x": 0.5, "y": 0.88},
            "walkingHint": "Follow the lantern corridor to the East Pavilion.",
            "tables": [
                {
                    "id": "t_dine_1",
                    "label": "Feast 1",
                    "seats": 8,
                    "tags": ["warm"],
                    "position": {"x": 0.28, "y": 0.4},
                },
                {
                    "id": "t_dine_2",
                    "label": "Feast 2",
                    "seats": 8,
                    "tags": ["accessible"],
                    "position": {"x": 0.56, "y": 0.4},
                },
            ],
        },
    ]


@router.get("/{event_id}")
def get_public_event_overview(
    event_id: EventIdPath,
    repo: EventRepoDep,
) -> dict[str, Any]:
    """Return public event overview, venue halls, schedule, and guest directory."""
    stored = repo.get(event_id)
    if stored is None:
        raise NotFoundError("Event not found.")
    event = stored.event
    halls = _build_halls(event)
    guests = [
        {
            "memberId": m.id,
            "name": m.name,
            "familyId": fam.id,
            "familyName": fam.name,
            "wheelchair": m.wheelchair,
            "uncertain": m.uncertain,
        }
        for fam in event.families
        for m in fam.members
    ]

    return {
        "eventId": event.id,
        "eventName": event.name,
        "eventDate": event.date.isoformat() if event.date is not None else None,
        "halls": halls,
        "schedule": [
            {
                "id": "sched_haldi",
                "title": "Mehendi & Haldi Ceremony",
                "timeRange": "10:00 AM – 1:00 PM",
                "hallId": "hall_haldi",
                "hallName": "Mehendi & Haldi Lawn",
                "status": "completed",
                "description": "Warm kahwa, winter snacks, and mehendi artists.",
            },
            {
                "id": "sched_wedding",
                "title": "Baraat & Wedding Ceremony",
                "timeRange": "4:00 PM – 7:00 PM",
                "hallId": "hall_wedding",
                "hallName": "Grand Mandap Hall",
                "status": "live",
                "description": "Main pheras inside the heated Grand Mandap Hall.",
            },
            {
                "id": "sched_dining",
                "title": "Wedding Feast & Reception",
                "timeRange": "7:30 PM – 10:30 PM",
                "hallId": "hall_dining",
                "hallName": "Royal Banquet Hall",
                "status": "upcoming",
                "description": "Seated family dinner and reception.",
            },
        ],
        "guests": guests,
    }


@router.get("/{event_id}/seat")
def get_public_guest_seat(
    event_id: EventIdPath,
    repo: EventRepoDep,
    request: Request,
    memberId: str = Query(..., min_length=1),
    hallId: str = Query("hall_wedding"),
) -> dict[str, Any] | None:
    """Resolve a guest's seat assignment for a hall, preferring the latest CP-SAT Plan."""
    stored = repo.get(event_id)
    if stored is None:
        raise NotFoundError("Event not found.")
    event = stored.event
    halls = _build_halls(event)
    hall = next((h for h in halls if h["id"] == hallId), halls[1] if len(halls) > 1 else halls[0])
    tables: list[dict[str, Any]] = hall["tables"]
    if not tables:
        return None

    member_lookup: dict[str, tuple[str, Any]] = {
        m.id: (fam.name, m) for fam in event.families for m in fam.members
    }
    if memberId not in member_lookup:
        return None
    target_family_name, target_member = member_lookup[memberId]

    table_buckets: dict[str, list[dict[str, str]]] = {t["id"]: [] for t in tables}

    latest_plans: dict[tuple[str, str], Plan] = getattr(request.app.state, "latest_plans", {})
    saved_plan = latest_plans.get((stored.owner_id, event_id))

    if saved_plan is not None and hall["id"] == "hall_wedding":
        for a in saved_plan.assignments:
            if a.member_id in member_lookup and a.table_id in table_buckets:
                fam_name, mem = member_lookup[a.member_id]
                table_buckets[a.table_id].append(
                    {"memberId": mem.id, "name": mem.name, "familyName": fam_name}
                )
    else:
        warm_tables = [t for t in tables if "warm" in t["tags"]]
        acc_tables = [t for t in tables if "accessible" in t["tags"]]
        for fam_idx, fam in enumerate(event.families):
            needs_acc = any(m.wheelchair for m in fam.members)
            has_senior = any(m.age >= 60 for m in fam.members)
            chosen = tables[fam_idx % len(tables)]
            if needs_acc and acc_tables:
                chosen = acc_tables[fam_idx % len(acc_tables)]
            elif has_senior and warm_tables:
                chosen = warm_tables[fam_idx % len(warm_tables)]
            for m in fam.members:
                table_buckets[chosen["id"]].append(
                    {"memberId": m.id, "name": m.name, "familyName": fam.name}
                )

    assigned_table = tables[0]
    assigned_list: list[dict[str, str]] = []
    seat_number = 1
    for t in tables:
        bucket = table_buckets[t["id"]]
        for idx, entry in enumerate(bucket):
            if entry["memberId"] == memberId:
                assigned_table = t
                assigned_list = bucket
                seat_number = idx + 1
                break

    return {
        "memberId": target_member.id,
        "memberName": target_member.name,
        "familyName": target_family_name,
        "hallId": hall["id"],
        "hallName": hall["name"],
        "tableId": assigned_table["id"],
        "tableLabel": assigned_table["label"],
        "tableTags": assigned_table["tags"],
        "seatNumber": seat_number,
        "tableSeats": assigned_table["seats"],
        "wheelchair": target_member.wheelchair,
        "tablemates": [
            {"memberId": e["memberId"], "name": e["name"], "familyName": e["familyName"]}
            for e in assigned_list
        ],
    }
