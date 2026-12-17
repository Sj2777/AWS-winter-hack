"""Comprehensive test suite and 450-guest benchmark for Shaadi Seating Optimization."""

from __future__ import annotations

import pytest
from shaadi_seating import (
    AgeGroup,
    FamilySide,
    Gender,
    Guest,
    MobilityNeed,
    OptimizationWeights,
    Relationship,
    RelationshipType,
    SeatFeature,
    ShaadiSeatingSolver,
    SolverConfig,
    Table,
    TableExclusivity,
    TableShape,
    VenueLayout,
)
from shaadi_seating.constraints.base import ConstraintContext, ConstraintRule
from shaadi_seating.formatter import format_table_roster, format_visual_layout_map
from shaadi_seating.geometry import PrecomputedGeometry, euclidean_dist
from shaadi_seating.models import RSVPStatus
from shaadi_seating.scenarios import build_shaadi_scenario


def _assert_all_hard_constraints_hold(
    guests: list[Guest],
    relationships: list[Relationship],
    venue: VenueLayout,
    seat_assignments: dict[str, str],
    table_assignments: dict[str, str],
) -> None:
    active = [g for g in guests if g.rsvp_status != RSVPStatus.CANCELLED]
    geom = PrecomputedGeometry.from_venue(venue)

    # 1. Every active guest has exactly one seat, no seat shared
    assert set(seat_assignments.keys()) == {g.id for g in active}
    assert len(set(seat_assignments.values())) == len(active)

    # 2. Capacity & forbidden seats & accessibility & locks
    table_counts: dict[str, int] = {}
    for g in active:
        s_id = seat_assignments[g.id]
        t_id = table_assignments[g.id]
        seat = geom.seats_by_id[s_id]
        table = geom.tables_by_id[t_id]
        assert seat.table_id == t_id
        table_counts[t_id] = table_counts.get(t_id, 0) + 1

        if g.locked_seat_id:
            assert s_id == g.locked_seat_id
        if g.locked_table_id:
            assert t_id == g.locked_table_id
        if seat.is_forbidden:
            assert g.locked_seat_id == s_id

        if g.mobility == MobilityNeed.WHEELCHAIR:
            assert SeatFeature.WHEELCHAIR_ACCESSIBLE in seat.features

        # Exclusivity (unless explicitly locked)
        if not (g.locked_table_id == t_id or g.locked_seat_id == s_id):
            if table.exclusivity == TableExclusivity.BRIDE_ONLY:
                assert g.side in (FamilySide.BRIDE, FamilySide.MUTUAL)
            elif table.exclusivity == TableExclusivity.GROOM_ONLY:
                assert g.side in (FamilySide.GROOM, FamilySide.MUTUAL)
            elif table.exclusivity == TableExclusivity.VIP_ONLY:
                assert g.is_vip or g.side == FamilySide.VIP
            elif table.exclusivity == TableExclusivity.ALL_LADIES:
                assert g.gender == Gender.FEMALE or g.age_group == AgeGroup.INFANT_TODDLER
            elif table.exclusivity == TableExclusivity.ALL_GENTS:
                assert g.gender == Gender.MALE

    for t_id, cnt in table_counts.items():
        assert cnt <= geom.tables_by_id[t_id].capacity

    # 3. Infant/toddler with guardian at same table AND adjacent seat
    for g in active:
        if g.age_group == AgeGroup.INFANT_TODDLER and g.guardian_id:
            assert table_assignments[g.id] == table_assignments[g.guardian_id]
            s_child = seat_assignments[g.id]
            s_guard = seat_assignments[g.guardian_id]
            assert s_guard in geom.adjacent_seats[s_child]

    # 4. Do-not-sit-together
    for rel in relationships:
        if rel.rel_type in (
            RelationshipType.DO_NOT_SIT_TOGETHER,
            RelationshipType.MEDICAL_SEPARATION,
        ):
            t_a = table_assignments[rel.guest_a]
            t_b = table_assignments[rel.guest_b]
            assert t_a != t_b
            if rel.min_table_distance > 0:
                dist = geom.table_distances[(t_a, t_b)]
                assert dist >= rel.min_table_distance

    # 5. Womanizer safety radius (3.5m): no women near or behind chair
    for g in active:
        if g.is_womanizer_risk:
            s1 = geom.seats_by_id[seat_assignments[g.id]]
            for other in active:
                if other.gender == Gender.FEMALE:
                    s2 = geom.seats_by_id[seat_assignments[other.id]]
                    assert euclidean_dist((s1.x, s1.y), (s2.x, s2.y)) > 3.5


def test_250_guest_shaadi_all_constraints_and_formatting() -> None:
    guests, rels, venue = build_shaadi_scenario(num_guests=250, seed=42)
    solver = ShaadiSeatingSolver(SolverConfig(stage1_time_limit_sec=8.0, num_workers=4))
    sol = solver.solve(guests, rels, venue)

    assert sol.status in ("OPTIMAL", "FEASIBLE")
    _assert_all_hard_constraints_hold(guests, rels, venue, sol.seat_assignments, sol.table_assignments)

    roster = format_table_roster(sol, guests, venue)
    layout_map = format_visual_layout_map(sol, venue)
    assert "Mandap Head Table" in roster
    assert "Ananya (Bride)" in roster
    assert "Venue Floorplan" in layout_map


def test_late_rsvp_warm_start_incremental_reopt() -> None:
    guests, rels, venue = build_shaadi_scenario(num_guests=220, seed=7)
    solver = ShaadiSeatingSolver(SolverConfig(stage1_time_limit_sec=5.0, num_workers=4))
    initial_sol = solver.solve(guests, rels, venue)
    assert initial_sol.status in ("OPTIMAL", "FEASIBLE")

    # Cancel 1 guest and add 2 late RSVPs (+1)
    guests[20].rsvp_status = RSVPStatus.CANCELLED
    cancelled_id = guests[20].id

    late_1 = Guest(
        id="G_LATE_1",
        name="Late Uncle Ramesh",
        side=FamilySide.BRIDE,
        age_group=AgeGroup.ADULT,
        rsvp_status=RSVPStatus.LATE_RSVP,
    )
    late_2 = Guest(
        id="G_LATE_2",
        name="Late +1 Kavita",
        side=FamilySide.BRIDE,
        age_group=AgeGroup.ADULT,
        rsvp_status=RSVPStatus.LATE_RSVP,
        plus_one_of="G_LATE_1",
    )
    guests.extend([late_1, late_2])
    rels.append(Relationship(guest_a="G_LATE_1", guest_b="G_LATE_2", rel_type=RelationshipType.SPOUSE))

    # Freeze 90% of confirmed guests
    fixed_ids = {g.id for g in guests[:195] if g.rsvp_status == RSVPStatus.CONFIRMED}
    reopt_sol = solver.solve(
        guests,
        rels,
        venue,
        previous_solution=initial_sol,
        fixed_guest_ids=fixed_ids,
        soft_anchor_previous=True,
    )

    assert reopt_sol.status in ("OPTIMAL", "FEASIBLE")
    assert cancelled_id not in reopt_sol.seat_assignments
    assert "G_LATE_1" in reopt_sol.seat_assignments
    assert "G_LATE_2" in reopt_sol.seat_assignments
    # No fixed guest was moved
    assert not (set(reopt_sol.moved_guests) & fixed_ids)
    _assert_all_hard_constraints_hold(
        guests, rels, venue, reopt_sol.seat_assignments, reopt_sol.table_assignments
    )


def test_infeasible_conflict_diagnostics() -> None:
    tables = [
        Table(id="T1", name="Only Table", shape=TableShape.ROUND, capacity=4, center_x=0, center_y=0),
    ]
    venue = VenueLayout(tables=tables)
    guests = [
        Guest(id="U1", name="Uncle 1", locked_table_id="T1"),
        Guest(id="U2", name="Uncle 2", locked_table_id="T1"),
    ]
    rels = [
        Relationship(guest_a="U1", guest_b="U2", rel_type=RelationshipType.DO_NOT_SIT_TOGETHER)
    ]
    solver = ShaadiSeatingSolver(SolverConfig(enable_diagnostics_on_infeasible=True))
    sol = solver.solve(guests, rels, venue)

    assert sol.status == "INFEASIBLE"
    assert len(sol.diagnostic_conflicts) > 0


def test_custom_extensible_constraint_rule() -> None:
    class SeparateByNamePrefixRule(ConstraintRule):
        name = "separate_prefix"
        is_hard = True

        def apply(self, ctx: ConstraintContext) -> None:
            for t_id in ctx.geometry.tables_by_id:
                ctx.add_hard_constraint(
                    ctx.x_table[("A1", t_id)] + ctx.x_table[("A2", t_id)] <= 1,
                    f"custom_sep_{t_id}",
                )

    tables = [
        Table(id="T1", name="Table 1", capacity=2, center_x=0, center_y=0),
        Table(id="T2", name="Table 2", capacity=2, center_x=10, center_y=0),
    ]
    venue = VenueLayout(tables=tables)
    guests = [Guest(id="A1", name="A1"), Guest(id="A2", name="A2")]

    solver = ShaadiSeatingSolver()
    solver.add_rule(SeparateByNamePrefixRule(), stage="table")
    sol = solver.solve(guests, [], venue)
    assert sol.status in ("OPTIMAL", "FEASIBLE")
    assert sol.table_assignments["A1"] != sol.table_assignments["A2"]


def test_450_guest_scale_benchmark() -> None:
    guests, rels, venue = build_shaadi_scenario(num_guests=450, seed=99)
    solver = ShaadiSeatingSolver(SolverConfig(stage1_time_limit_sec=10.0, num_workers=8))
    sol = solver.solve(guests, rels, venue)

    assert sol.status in ("OPTIMAL", "FEASIBLE")
    assert sol.solve_time_sec < 15.0
    _assert_all_hard_constraints_hold(guests, rels, venue, sol.seat_assignments, sol.table_assignments)
