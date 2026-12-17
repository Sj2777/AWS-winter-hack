"""Export invited guests, attending guests (with seating), and relationships to Excel (.xlsx)."""

from __future__ import annotations

from pathlib import Path
import pandas as pd

from shaadi_seating.geometry import PrecomputedGeometry
from shaadi_seating.models import AgeGroup, Guest, RSVPStatus, Relationship, RelationshipType, SeatingSolution, VenueLayout
from shaadi_seating.scenarios import build_shaadi_scenario
from shaadi_seating.solver import ShaadiSeatingSolver, SolverConfig


def build_tablewise_relationships_rows(
    guests: list[Guest],
    rels: list[Relationship],
    venue: VenueLayout,
    sol: SeatingSolution,
) -> list[dict]:
    """Build a table-wise, human-readable relationships sheet for planners."""
    geom = PrecomputedGeometry.from_venue(venue)
    guests_by_id = {g.id: g for g in guests}
    tables_by_id = {t.id: t for t in venue.tables}
    seats_by_id = geom.seats_by_id

    # Index relationships per guest
    rel_map: dict[str, list[tuple[str, Relationship]]] = {g.id: [] for g in guests}
    for r in rels:
        if r.guest_a in rel_map:
            rel_map[r.guest_a].append((r.guest_b, r))
        if r.guest_b in rel_map:
            rel_map[r.guest_b].append((r.guest_a, r))

    rows: list[dict] = []
    for table in venue.tables:
        seated = []
        for g in guests:
            if g.rsvp_status == RSVPStatus.CANCELLED:
                continue
            if sol.table_assignments.get(g.id) == table.id:
                s_id = sol.seat_assignments.get(g.id, "")
                s_idx = seats_by_id[s_id].seat_index if s_id in seats_by_id else 999
                seated.append((s_idx, s_id, g))
        seated.sort(key=lambda item: item[0])

        for s_idx, s_id, g in seated:
            same_table_rels: list[str] = []
            other_table_rels: list[str] = []

            if g.guardian_id and g.guardian_id in guests_by_id:
                guard = guests_by_id[g.guardian_id]
                gt = sol.table_assignments.get(guard.id, "")
                gs = sol.seat_assignments.get(guard.id, "")
                entry = f"Mother/Guardian: {guard.name} ({gs})"
                (same_table_rels if gt == table.id else other_table_rels).append(entry)

            for other_id, r in rel_map.get(g.id, []):
                other = guests_by_id.get(other_id)
                if not other or other.rsvp_status == RSVPStatus.CANCELLED:
                    continue
                ot = sol.table_assignments.get(other_id, "")
                if r.rel_type in (RelationshipType.DO_NOT_SIT_TOGETHER, RelationshipType.MEDICAL_SEPARATION):
                    dist = round(geom.table_distances.get((table.id, ot), 0.0), 1)
                    note = f" [{r.notes}]" if r.notes else ""
                    other_table_rels.append(f"DO NOT SIT WITH: {other.name} (at {ot}, {dist}m away){note}")
                elif r.rel_type == RelationshipType.SPOUSE:
                    label = f"Spouse: {other.name}" + ("" if r.prefer_together else " [prefers separate]")
                    (same_table_rels if ot == table.id else other_table_rels).append(
                        label if ot == table.id else f"{label} (at {ot})"
                    )
                elif r.rel_type == RelationshipType.COUSIN_GROUP:
                    (same_table_rels if ot == table.id else other_table_rels).append(
                        f"Cousin: {other.name}" + ("" if ot == table.id else f" (at {ot})")
                    )
                elif r.rel_type == RelationshipType.FRIEND_GROUP:
                    (same_table_rels if ot == table.id else other_table_rels).append(
                        f"Friend: {other.name}" + ("" if ot == table.id else f" (at {ot})")
                    )
                elif r.rel_type == RelationshipType.GUARDIAN_CHILD:
                    (same_table_rels if ot == table.id else other_table_rels).append(
                        f"Guardian/Child: {other.name}" + ("" if ot == table.id else f" (at {ot})")
                    )

            # Remaining peers at same table: show ONLY the first matching parameter,
            # and skip community/language if everyone at the table shares it.
            matched_ids = {oid for oid, _ in rel_map.get(g.id, [])}
            all_peers = [pg for _, _, pg in seated if pg.id != g.id]
            if g.family_group_id:
                same_fam = [
                    pg for pg in all_peers
                    if pg.id not in matched_ids and pg.family_group_id == g.family_group_id
                ]
                if same_fam:
                    fam_labels = []
                    for pg in same_fam:
                        matched_ids.add(pg.id)
                        fam_labels.append(f"{pg.name} ({pg.family_role})" if pg.family_role else pg.name)
                    same_table_rels.append(f"{g.family_group_id}: {', '.join(fam_labels)}")

            all_same_comm = bool(g.community and all_peers and all(pg.community == g.community for pg in all_peers))
            if g.community and not all_same_comm:
                same_comm = [pg for pg in all_peers if pg.id not in matched_ids and pg.community == g.community]
                if same_comm:
                    for pg in same_comm:
                        matched_ids.add(pg.id)
                    same_table_rels.append(f"Community ({g.community}): {', '.join(pg.name for pg in same_comm)}")

            if g.languages:
                lang0 = g.languages[0]
                all_same_lang = bool(all_peers and all(pg.languages and pg.languages[0] == lang0 for pg in all_peers))
                if not all_same_lang:
                    same_lang_only = [
                        pg for pg in all_peers
                        if pg.id not in matched_ids and pg.languages and pg.languages[0] == lang0
                    ]
                    if same_lang_only:
                        same_table_rels.append(f"Speaks {lang0}: {', '.join(pg.name for pg in same_lang_only)}")

            notes: list[str] = []
            if g.locked_table_id or g.locked_seat_id:
                notes.append("Locked")
            if g.age_group == AgeGroup.INFANT_TODDLER:
                notes.append("Toddler (adjacent to guardian)")
            if g.mobility.value != "none":
                notes.append(g.mobility.value)
            if g.must_leave_early:
                notes.append("Early exit")

            rows.append(
                {
                    "Table ID": table.id,
                    "Table Name": table.name,
                    "Seat": f"S{s_idx + 1}",
                    "Guest ID": g.id,
                    "Guest Name": g.name,
                    "Family Side": g.side.value,
                    "Relationships at This Table": "; ".join(same_table_rels) if same_table_rels else "—",
                    "Conflicts / Links at Other Tables": "; ".join(other_table_rels) if other_table_rels else "—",
                    "Special Notes": ", ".join(notes) if notes else "—",
                }
            )
    return rows


def export_shaadi_excels(
    output_dir: Path,
    num_invited: int = 250,
    seed: int = 42,
) -> tuple[Path, Path, Path]:
    """Generate the 3 requested Excel workbooks in `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    guests, rels, venue = build_shaadi_scenario(num_guests=num_invited, seed=seed)

    # Mark a few non-locked guests as CANCELLED and a couple as LATE_RSVP for realism
    for i, g in enumerate(guests):
        if i in (25, 41, 63, 87, 105, 129, 147, 171, 193, 215, 231, 243) and not (
            g.locked_table_id or g.locked_seat_id or g.guardian_id
        ):
            g.rsvp_status = RSVPStatus.CANCELLED
        elif i in (244, 245):
            g.rsvp_status = RSVPStatus.LATE_RSVP

    solver = ShaadiSeatingSolver(SolverConfig(stage1_time_limit_sec=8.0, num_workers=8))
    sol: SeatingSolution = solver.solve(guests, rels, venue)
    guests_by_id = {g.id: g for g in guests}
    tables_by_id = {t.id: t for t in venue.tables}

    # 1. All Guests Invited
    invited_rows = [
        {
            "Guest ID": g.id,
            "Full Name": g.name,
            "Family Side": g.side.value,
            "Age Group": g.age_group.value,
            "Gender": g.gender.value,
            "RSVP Status": g.rsvp_status.value,
            "Languages": ", ".join(g.languages),
            "Community": g.community or "",
            "VIP Tier": g.vip_tier if g.is_vip else 0,
            "Mobility Need": g.mobility.value,
        }
        for g in guests
    ]
    path_invited = output_dir / "1_all_guests_invited.xlsx"
    pd.DataFrame(invited_rows).to_excel(path_invited, index=False, sheet_name="All Invited")

    # 2. Guests Attending (with assigned Table & Seat)
    attending_rows = []
    for g in guests:
        if g.rsvp_status == RSVPStatus.CANCELLED:
            continue
        t_id = sol.table_assignments.get(g.id, "")
        t_name = tables_by_id[t_id].name if t_id in tables_by_id else ""
        attending_rows.append(
            {
                "Guest ID": g.id,
                "Full Name": g.name,
                "Family Side": g.side.value,
                "RSVP Status": g.rsvp_status.value,
                "Assigned Table ID": t_id,
                "Assigned Table Name": t_name,
                "Assigned Seat": sol.seat_assignments.get(g.id, ""),
                "Age Group": g.age_group.value,
                "Mobility Need": g.mobility.value,
                "Early Exit": "Yes" if g.must_leave_early else "No",
                "Alcohol Consumer": "Yes" if g.alcohol_consumer else "No",
                "Conservative Elder": "Yes" if g.conservative_elder else "No",
                "Guardian ID": g.guardian_id or "",
            }
        )
    path_attending = output_dir / "2_guests_attending.xlsx"
    pd.DataFrame(attending_rows).to_excel(path_attending, index=False, sheet_name="Attending Guests")

    # 3. Table-Wise Relationships
    rel_rows = build_tablewise_relationships_rows(guests, rels, venue, sol)
    path_rels = output_dir / "3_guest_relationships.xlsx"
    pd.DataFrame(rel_rows).to_excel(path_rels, index=False, sheet_name="Table-Wise Relationships")

    return path_invited, path_attending, path_rels


if __name__ == "__main__":
    p1, p2, p3 = export_shaadi_excels(Path("exports"))
    print("Created:", p1, p2, p3)
