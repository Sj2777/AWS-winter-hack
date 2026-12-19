"""Serialize the current guest list as a CSV."""

import csv
import io

from app.domain.models import Event, Guest


def export_guests_csv(event: Event, guests: list[Guest] | None = None) -> str:
    def safe_cell(value: str) -> str:
        # Spreadsheet programs can evaluate formula-prefixed guest input.
        if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
            return "'" + value
        return value

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    if guests is not None and (guests or not event.families):
        writer.writerow(["Name", "Age", "Family Side", "VIP Tier", "Mobility Need"])
        for guest in guests:
            row = [
                guest.name,
                guest.age,
                guest.family_side or "",
                guest.vip_tier,
                "wheelchair" if guest.wheelchair else "none",
            ]
            writer.writerow(
                [safe_cell(value) if isinstance(value, str) else value for value in row]
            )
        return output.getvalue()
    writer.writerow(
        [
            "Family",
            "Name",
            "Age",
            "Uncertain",
            "Wheelchair",
            "Gender",
            "Community",
            "Languages",
            "Relation",
            "Family Side",
            "Traits",
            "Family ID",
            "Guest ID",
            "RSVP Note",
        ]
    )
    for family in event.families:
        for member in family.members:
            row = [
                family.name,
                member.name,
                member.age,
                member.uncertain,
                member.wheelchair,
                member.gender or "",
                member.community or "",
                "; ".join(member.languages or []),
                member.relation or "",
                member.family_side or "",
                "; ".join(member.traits or []),
                family.id,
                member.id,
                member.rsvp_note or "",
            ]
            writer.writerow(
                [safe_cell(value) if isinstance(value, str) else value for value in row]
            )
    return output.getvalue()
