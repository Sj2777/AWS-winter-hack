"""Serialize the current guest list as a CSV."""

import csv
import io

from app.domain.models import Event


def export_guests_csv(event: Event) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([
        "Family", "Name", "Age", "Uncertain", "Wheelchair", "Gender",
        "Community", "Languages", "Relation", "Family Side", "Traits",
        "Family ID", "Guest ID", "RSVP Note",
    ])
    for family in event.families:
        for member in family.members:
            writer.writerow([
                family.name, member.name, member.age, member.uncertain, member.wheelchair,
                member.gender or "", member.community or "", "; ".join(member.languages or []),
                member.relation or "", member.family_side or "", "; ".join(member.traits or []),
                family.id, member.id, member.rsvp_note or "",
            ])
    return output.getvalue()
