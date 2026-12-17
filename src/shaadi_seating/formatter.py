"""Human-readable table rosters, visual layout summaries, and re-optimization diffs."""

from __future__ import annotations

from collections import defaultdict
from shaadi_seating.models import (
    AgeGroup,
    Guest,
    MobilityNeed,
    SeatingSolution,
    VenueLayout,
)


def format_table_roster(
    solution: SeatingSolution,
    guests: list[Guest],
    venue: VenueLayout,
) -> str:
    """Format a planner-friendly table-wise seating chart with tags and objective summary."""
    guests_by_id = {g.id: g for g in guests}
    tables_by_id = {t.id: t for t in venue.tables}
    seats_by_id = {s.id: s for t in venue.tables for s in t.seats}

    by_table: dict[str, list[tuple[int, Guest, str]]] = defaultdict(list)
    for g_id, s_id in solution.seat_assignments.items():
        g = guests_by_id.get(g_id)
        s = seats_by_id.get(s_id)
        if g and s:
            by_table[s.table_id].append((s.seat_index, g, s_id))

    lines: list[str] = []
    lines.append(f"=== {venue.name} — Seating Plan ===")
    lines.append(
        f"Status: {solution.status} | Solve Time: {solution.solve_time_sec}s | "
        f"Total Score: {solution.objective_value:,.0f} | Seated: {len(solution.seat_assignments)}"
    )

    if solution.diagnostic_conflicts:
        lines.append("\n[CONFLICTS DETECTED]")
        for c in solution.diagnostic_conflicts:
            lines.append(f"  - {c}")
        return "\n".join(lines)

    if solution.moved_guests:
        lines.append(f"Moved Guests (vs previous plan): {len(solution.moved_guests)}")

    lines.append("")
    for t in venue.tables:
        seated = sorted(by_table.get(t.id, []), key=lambda item: item[0])
        lines.append(
            f"--- {t.name} ({t.id}) | {len(seated)}/{t.capacity} | "
            f"Shape: {t.shape.value} | Excl: {t.exclusivity.value} | Prestige: {t.prestige_score}/10 ---"
        )
        if not seated:
            lines.append("  (Empty)")
            continue
        for idx, g, s_id in seated:
            tags: list[str] = [g.side.value.upper()]
            if g.is_vip:
                tags.append(f"VIP-{g.vip_tier}")
            if g.mobility != MobilityNeed.NONE:
                tags.append(g.mobility.value.upper())
            if g.age_group == AgeGroup.INFANT_TODDLER:
                tags.append(f"TODDLER(guard:{g.guardian_id})")
            elif g.age_group in (AgeGroup.ELDER, AgeGroup.SENIOR_ELDER):
                tags.append("ELDER")
            if g.must_leave_early:
                tags.append("EARLY-EXIT")
            if g.alcohol_consumer:
                tags.append("ALC")
            if g.conservative_elder:
                tags.append("CONSERVATIVE")
            if g.locked_table_id or g.locked_seat_id:
                tags.append("LOCKED")
            lines.append(f"  Seat {idx + 1:2d} ({s_id}): {g.name:<24} [{', '.join(tags)}]")
        lines.append("")

    if solution.objective_breakdown:
        lines.append("=== Objective Breakdown ===")
        for cat, val in sorted(solution.objective_breakdown.items(), key=lambda x: -abs(x[1])):
            lines.append(f"  {cat:<28}: {val:10,.1f}")

    return "\n".join(lines)


def format_visual_layout_map(
    solution: SeatingSolution,
    venue: VenueLayout,
) -> str:
    """Render a compact 2D ASCII/text floorplan showing tables, stage, buffet, and occupancy."""
    occ: dict[str, int] = defaultdict(int)
    for t_id in solution.table_assignments.values():
        occ[t_id] += 1

    lines = [f"=== Venue Floorplan ({venue.name}) ==="]
    lines.append(f"Stage: {venue.stage_pos} | Buffet: {venue.buffet_pos} | Exits: {venue.exit_positions}")
    lines.append(f"{'Table':<18} {'Coords (x,y)':<15} {'Occ':<8} {'Zone Highlights'}")
    lines.append("-" * 72)
    for t in sorted(venue.tables, key=lambda tbl: (-tbl.center_y, tbl.center_x)):
        highlights = []
        if t.near_stage_score >= 8:
            highlights.append("Near-Stage")
        if t.quiet_score >= 8:
            highlights.append("Quiet")
        if t.near_restroom_score >= 8:
            highlights.append("Near-Restroom")
        if t.near_exit_score >= 8:
            highlights.append("Near-Exit")
        if t.exclusivity.value != "open":
            highlights.append(t.exclusivity.value)
        lines.append(
            f"{t.name:<18} ({t.center_x:5.1f},{t.center_y:5.1f})  "
            f"{occ[t.id]:2d}/{t.capacity:<2d}   {', '.join(highlights)}"
        )
    return "\n".join(lines)
