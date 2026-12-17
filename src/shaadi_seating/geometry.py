"""Venue geometry pre-computation: distance, adjacency, and seat-feature compatibility."""

from __future__ import annotations

import math
from dataclasses import dataclass
from shaadi_seating.models import (
    AgeGroup,
    Guest,
    MobilityNeed,
    Seat,
    SeatFeature,
    Table,
    TableShape,
    VenueLayout,
)


def euclidean_dist(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


@dataclass
class PrecomputedGeometry:
    """Precomputed matrices and lookups for fast CP-SAT model construction."""

    tables_by_id: dict[str, Table]
    seats_by_id: dict[str, Seat]
    table_seats: dict[str, list[Seat]]
    seat_to_table: dict[str, str]
    table_distances: dict[tuple[str, str], float]
    seat_distances: dict[tuple[str, str], float]
    adjacent_seats: dict[str, set[str]]  # seat_id -> set of adjacent seat_ids at same table

    @classmethod
    def from_venue(cls, venue: VenueLayout) -> "PrecomputedGeometry":
        tables_by_id: dict[str, Table] = {}
        seats_by_id: dict[str, Seat] = {}
        table_seats: dict[str, list[Seat]] = {}
        seat_to_table: dict[str, str] = {}
        adjacent_seats: dict[str, set[str]] = {}

        for table in venue.tables:
            # Auto-generate seats if not explicitly provided
            if not table.seats:
                table.seats = generate_table_seats(table, venue)
            tables_by_id[table.id] = table
            table_seats[table.id] = table.seats

            for seat in table.seats:
                seats_by_id[seat.id] = seat
                seat_to_table[seat.id] = table.id
                adjacent_seats[seat.id] = set()

            # Compute intra-table adjacency based on table shape & seat index
            n = len(table.seats)
            if n > 1:
                for i in range(n):
                    s_curr = table.seats[i].id
                    if table.shape == TableShape.ROUND:
                        s_next = table.seats[(i + 1) % n].id
                        s_prev = table.seats[(i - 1) % n].id
                        adjacent_seats[s_curr].update([s_next, s_prev])
                    elif table.shape in (TableShape.RECTANGULAR, TableShape.BANQUET_LONG):
                        # Linear sides + across-table adjacency if two rows
                        if i + 1 < n:
                            adjacent_seats[s_curr].add(table.seats[i + 1].id)
                        if i - 1 >= 0:
                            adjacent_seats[s_curr].add(table.seats[i - 1].id)
                        # Opposite seat across narrow rectangular table
                        half = n // 2
                        if n >= 4 and (i + half) < n:
                            opp = table.seats[i + half].id
                            adjacent_seats[s_curr].add(opp)
                            adjacent_seats[opp].add(s_curr)
                    else:  # HEAD_TABLE
                        if i + 1 < n:
                            adjacent_seats[s_curr].add(table.seats[i + 1].id)
                        if i - 1 >= 0:
                            adjacent_seats[s_curr].add(table.seats[i - 1].id)

        # Precompute inter-table distances
        table_distances: dict[tuple[str, str], float] = {}
        table_ids = list(tables_by_id.keys())
        for t1 in table_ids:
            p1 = (tables_by_id[t1].center_x, tables_by_id[t1].center_y)
            for t2 in table_ids:
                p2 = (tables_by_id[t2].center_x, tables_by_id[t2].center_y)
                table_distances[(t1, t2)] = euclidean_dist(p1, p2)

        # Precompute intra-table seat distances (and inter-table where needed)
        seat_distances: dict[tuple[str, str], float] = {}
        all_seats = list(seats_by_id.values())
        for s1 in all_seats:
            for s2 in all_seats:
                if s1.table_id == s2.table_id:
                    seat_distances[(s1.id, s2.id)] = euclidean_dist((s1.x, s1.y), (s2.x, s2.y))

        return cls(
            tables_by_id=tables_by_id,
            seats_by_id=seats_by_id,
            table_seats=table_seats,
            seat_to_table=seat_to_table,
            table_distances=table_distances,
            seat_distances=seat_distances,
            adjacent_seats=adjacent_seats,
        )

    def seats_within_radius(self, seat_id: str, radius_m: float) -> list[str]:
        """Return all seat IDs (same or neighboring tables, including behind chair) within `radius_m`."""
        s1 = self.seats_by_id[seat_id]
        result: list[str] = []
        for s2_id, s2 in self.seats_by_id.items():
            if s2_id == seat_id:
                continue
            if euclidean_dist((s1.x, s1.y), (s2.x, s2.y)) <= radius_m:
                result.append(s2_id)
        return result


def generate_table_seats(table: Table, venue: VenueLayout, radius: float = 1.5) -> list[Seat]:
    """Generate physical seat coordinates and environmental features for a table."""
    seats: list[Seat] = []
    n = table.capacity
    for i in range(n):
        if table.shape == TableShape.ROUND:
            angle = 2 * math.pi * i / n
            sx = table.center_x + radius * math.cos(angle)
            sy = table.center_y + radius * math.sin(angle)
        elif table.shape == TableShape.HEAD_TABLE:
            sx = table.center_x + (i - (n - 1) / 2.0) * 0.9
            sy = table.center_y
        else:  # RECTANGULAR / BANQUET_LONG
            half = math.ceil(n / 2)
            row = 0 if i < half else 1
            col = i if i < half else i - half
            sx = table.center_x + (col - (half - 1) / 2.0) * 0.9
            sy = table.center_y + (0.8 if row == 0 else -0.8)

        features: set[SeatFeature] = set()
        pos = (sx, sy)

        if venue.stage_pos and euclidean_dist(pos, venue.stage_pos) < 8.0:
            features.add(SeatFeature.NEAR_STAGE)
        if any(euclidean_dist(pos, ex) < 7.0 for ex in venue.exit_positions):
            features.add(SeatFeature.NEAR_EXIT)
        if any(euclidean_dist(pos, rr) < 7.0 for rr in venue.restroom_positions):
            features.add(SeatFeature.NEAR_RESTROOM)
        if venue.buffet_pos and euclidean_dist(pos, venue.buffet_pos) < 7.0:
            features.add(SeatFeature.NEAR_BUFFET)
        if any(euclidean_dist(pos, sp) < 6.0 for sp in venue.speaker_positions):
            features.add(SeatFeature.NEAR_SPEAKER)
        if any(euclidean_dist(pos, ac) < 5.0 for ac in venue.ac_vent_positions):
            features.add(SeatFeature.NEAR_AC_VENT)

        # Default first 2 seats of accessible tables as wheelchair/legroom friendly
        if i == 0:
            features.add(SeatFeature.WHEELCHAIR_ACCESSIBLE)
            features.add(SeatFeature.EXTRA_LEGROOM)

        seats.append(
            Seat(
                id=f"{table.id}_S{i + 1}",
                table_id=table.id,
                seat_index=i,
                x=round(sx, 2),
                y=round(sy, 2),
                features=features,
                prestige_score=table.prestige_score,
            )
        )
    return seats


def is_seat_compatible_with_guest(guest: Guest, seat: Seat) -> bool:
    """Hard compatibility check between a guest's physical/access needs and a seat."""
    if seat.is_forbidden or SeatFeature.RESERVED_FORBIDDEN in seat.features:
        return guest.locked_seat_id == seat.id

    if guest.mobility == MobilityNeed.WHEELCHAIR:
        return SeatFeature.WHEELCHAIR_ACCESSIBLE in seat.features

    if guest.mobility in (MobilityNeed.WALKER, MobilityNeed.LIMITED_MOBILITY):
        return (
            SeatFeature.WHEELCHAIR_ACCESSIBLE in seat.features
            or SeatFeature.EXTRA_LEGROOM in seat.features
            or SeatFeature.NEAR_EXIT in seat.features
            or SeatFeature.NEAR_RESTROOM in seat.features
        )

    if guest.age_group in (AgeGroup.ELDER, AgeGroup.SENIOR_ELDER):
        # Elders shouldn't be forced into explicitly forbidden seats; AC/speaker are soft penalties
        pass

    return True
