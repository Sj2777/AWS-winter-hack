"""Hard constraints for Indian Wedding (Shaadi) seating (must never be violated)."""

from __future__ import annotations

from shaadi_seating.constraints.base import ConstraintContext, ConstraintRule
from shaadi_seating.geometry import is_seat_compatible_with_guest
from shaadi_seating.models import (
    AgeGroup,
    FamilySide,
    Gender,
    MobilityNeed,
    RelationshipType,
    TableExclusivity,
)


class ExactlyOneTableRule(ConstraintRule):
    name = "exactly_one_table"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        table_ids = list(ctx.geometry.tables_by_id.keys())
        for g in ctx.guests:
            vars_for_g = [ctx.x_table[(g.id, t)] for t in table_ids if (g.id, t) in ctx.x_table]
            ctx.add_hard_constraint(sum(vars_for_g) == 1, f"one_table_{g.id}")


class TableCapacityRule(ConstraintRule):
    name = "table_capacity"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        for t_id, table in ctx.geometry.tables_by_id.items():
            # Count non-forbidden seats as effective capacity
            usable_seats = sum(
                1 for s in ctx.geometry.table_seats[t_id] if not s.is_forbidden
            )
            cap = min(table.capacity, usable_seats) if table.seats else table.capacity
            vars_for_t = [ctx.x_table[(g.id, t_id)] for g in ctx.guests if (g.id, t_id) in ctx.x_table]
            if vars_for_t:
                ctx.add_hard_constraint(sum(vars_for_t) <= cap, f"cap_{t_id}")


class TableAccessibleCapacityRule(ConstraintRule):
    """Ensure Stage 1 never assigns more wheelchair/limited-mobility guests than compatible seats."""

    name = "table_accessible_capacity"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        wheelchair_guests = [g for g in ctx.guests if g.mobility == MobilityNeed.WHEELCHAIR]
        limited_guests = [
            g for g in ctx.guests if g.mobility in (MobilityNeed.WALKER, MobilityNeed.LIMITED_MOBILITY)
        ]

        for t_id, seats in ctx.geometry.table_seats.items():
            wc_seats = sum(
                1 for s in seats if not s.is_forbidden and any(
                    f.value == "wheelchair_accessible" for f in s.features
                )
            )
            if wheelchair_guests:
                wc_vars = [ctx.x_table[(g.id, t_id)] for g in wheelchair_guests if (g.id, t_id) in ctx.x_table]
                if wc_vars:
                    ctx.add_hard_constraint(sum(wc_vars) <= wc_seats, f"wc_cap_{t_id}")

            acc_seats = sum(
                1 for s in seats if not s.is_forbidden and any(
                    f.value in ("wheelchair_accessible", "extra_legroom", "near_exit", "near_restroom")
                    for f in s.features
                )
            )
            all_mob_guests = wheelchair_guests + limited_guests
            if all_mob_guests:
                mob_vars = [ctx.x_table[(g.id, t_id)] for g in all_mob_guests if (g.id, t_id) in ctx.x_table]
                if mob_vars:
                    ctx.add_hard_constraint(sum(mob_vars) <= acc_seats, f"mob_cap_{t_id}")


class LockedTableRule(ConstraintRule):
    name = "locked_table"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        for g in ctx.guests:
            target_table = g.locked_table_id
            if g.locked_seat_id and g.locked_seat_id in ctx.geometry.seat_to_table:
                target_table = ctx.geometry.seat_to_table[g.locked_seat_id]
            if target_table and (g.id, target_table) in ctx.x_table:
                ctx.add_hard_constraint(ctx.x_table[(g.id, target_table)] == 1, f"lock_table_{g.id}")


class TableExclusivityRule(ConstraintRule):
    name = "table_exclusivity"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        for t_id, table in ctx.geometry.tables_by_id.items():
            if table.exclusivity == TableExclusivity.OPEN:
                continue
            for g in ctx.guests:
                if (g.id, t_id) not in ctx.x_table:
                    continue
                if g.locked_table_id == t_id or (
                    g.locked_seat_id and ctx.geometry.seat_to_table.get(g.locked_seat_id) == t_id
                ):
                    continue  # Explicit lock overrides exclusivity
                allowed = True
                if table.exclusivity == TableExclusivity.BRIDE_ONLY:
                    allowed = g.side in (FamilySide.BRIDE, FamilySide.MUTUAL)
                elif table.exclusivity == TableExclusivity.GROOM_ONLY:
                    allowed = g.side in (FamilySide.GROOM, FamilySide.MUTUAL)
                elif table.exclusivity == TableExclusivity.VIP_ONLY:
                    allowed = g.is_vip or g.side == FamilySide.VIP
                elif table.exclusivity == TableExclusivity.ALL_LADIES:
                    allowed = g.gender == Gender.FEMALE or g.age_group == AgeGroup.INFANT_TODDLER
                elif table.exclusivity == TableExclusivity.ALL_GENTS:
                    allowed = g.gender == Gender.MALE

                if not allowed:
                    ctx.add_hard_constraint(ctx.x_table[(g.id, t_id)] == 0, f"excl_{t_id}_{g.id}")


class InfantWithGuardianTableRule(ConstraintRule):
    """Small children (infants/toddlers) must sit at the same table as their mother/guardian."""

    name = "infant_with_guardian_table"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        pairs: set[tuple[str, str]] = set()
        for g in ctx.guests:
            if g.age_group == AgeGroup.INFANT_TODDLER and g.guardian_id and g.guardian_id in ctx.guests_by_id:
                pairs.add((g.id, g.guardian_id))
        for rel in ctx.relationships:
            if rel.rel_type == RelationshipType.GUARDIAN_CHILD:
                if rel.guest_a in ctx.guests_by_id and rel.guest_b in ctx.guests_by_id:
                    pairs.add((rel.guest_a, rel.guest_b))

        table_ids = list(ctx.geometry.tables_by_id.keys())
        for child_id, guard_id in pairs:
            for t_id in table_ids:
                if (child_id, t_id) in ctx.x_table and (guard_id, t_id) in ctx.x_table:
                    ctx.add_hard_constraint(
                        ctx.x_table[(child_id, t_id)] == ctx.x_table[(guard_id, t_id)],
                        f"guardian_{child_id}_{guard_id}_{t_id}",
                    )


class DoNotSitTogetherTableRule(ConstraintRule):
    """Enforce explicit do-not-sit-together pairs (feuding uncles, ex-partners, medical separation)."""

    name = "do_not_sit_together_table"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        table_ids = list(ctx.geometry.tables_by_id.keys())
        for rel in ctx.relationships:
            if rel.rel_type not in (
                RelationshipType.DO_NOT_SIT_TOGETHER,
                RelationshipType.MEDICAL_SEPARATION,
            ):
                continue
            a, b = rel.guest_a, rel.guest_b
            if a not in ctx.guests_by_id or b not in ctx.guests_by_id:
                continue

            # Never at the same table
            for t_id in table_ids:
                if (a, t_id) in ctx.x_table and (b, t_id) in ctx.x_table:
                    ctx.add_hard_constraint(
                        ctx.x_table[(a, t_id)] + ctx.x_table[(b, t_id)] <= 1,
                        f"dnst_{a}_{b}_{t_id}",
                    )

            # If a minimum physical table distance is specified (e.g., 8m apart)
            if rel.min_table_distance > 0:
                for t1 in table_ids:
                    for t2 in table_ids:
                        if t1 == t2:
                            continue
                        dist = ctx.geometry.table_distances.get((t1, t2), 999.0)
                        if dist < rel.min_table_distance:
                            if (a, t1) in ctx.x_table and (b, t2) in ctx.x_table:
                                ctx.add_hard_constraint(
                                    ctx.x_table[(a, t1)] + ctx.x_table[(b, t2)] <= 1,
                                    f"dnst_dist_{a}_{b}_{t1}_{t2}",
                                )


class WomanizerSafetyTableRule(ConstraintRule):
    """Keep drunk/womanizer-risk guests out of head/VIP/ladies tables and ensure room for male buffer."""

    name = "womanizer_safety_table"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        risk_guests = [g for g in ctx.guests if g.is_womanizer_risk]
        if not risk_guests:
            return
        female_guests = [g for g in ctx.guests if g.gender == Gender.FEMALE]
        for rg in risk_guests:
            for t_id, table in ctx.geometry.tables_by_id.items():
                if (rg.id, t_id) not in ctx.x_table:
                    continue
                # Never at head table or VIP/ladies tables
                if table.id == "T_HEAD" or table.exclusivity in (
                    TableExclusivity.ALL_LADIES,
                    TableExclusivity.VIP_ONLY,
                ):
                    ctx.add_hard_constraint(ctx.x_table[(rg.id, t_id)] == 0, f"wom_excl_{rg.id}_{t_id}")
                    continue
                # Zero women at the risk guest's own table
                fem_vars = [ctx.x_table[(fg.id, t_id)] for fg in female_guests if (fg.id, t_id) in ctx.x_table]
                if fem_vars:
                    ctx.add_hard_constraint(
                        sum(fem_vars) <= table.capacity * (1 - ctx.x_table[(rg.id, t_id)]),
                        f"wom_no_fem_table_{rg.id}_{t_id}",
                    )
                # Ensure he does NOT sit alone: at least 3 other male guests at his table
                male_vars = [
                    ctx.x_table[(mg.id, t_id)]
                    for mg in ctx.guests
                    if mg.gender == Gender.MALE and mg.id != rg.id and (mg.id, t_id) in ctx.x_table
                ]
                if male_vars and table.capacity >= 4:
                    ctx.add_hard_constraint(
                        sum(male_vars) >= 3 * ctx.x_table[(rg.id, t_id)],
                        f"wom_has_male_company_{rg.id}_{t_id}",
                    )
                # Ensure neighboring tables within 7m have at least 4 non-female seats for back-of-chair buffer
                for t2_id, t2 in ctx.geometry.tables_by_id.items():
                    if t2_id == t_id:
                        continue
                    if ctx.geometry.table_distances.get((t_id, t2_id), 999.0) <= 7.2:
                        fem_t2 = [ctx.x_table[(fg.id, t2_id)] for fg in female_guests if (fg.id, t2_id) in ctx.x_table]
                        if fem_t2:
                            max_fem_t2 = max(0, t2.capacity - 4)
                            ctx.add_hard_constraint(
                                sum(fem_t2) <= max_fem_t2 + t2.capacity * (1 - ctx.x_table[(rg.id, t_id)]),
                                f"wom_nbr_buf_{rg.id}_{t_id}_{t2_id}",
                            )


# ---------------------------------------------------------------------------
# Stage 2: Seat-Level Hard Constraints
# ---------------------------------------------------------------------------

class ExactlyOneSeatRule(ConstraintRule):
    name = "exactly_one_seat"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        seat_ids = list({s_id for (_, s_id) in ctx.x_seat.keys()})
        for g in ctx.guests:
            vars_g = [ctx.x_seat[(g.id, s)] for s in seat_ids if (g.id, s) in ctx.x_seat]
            if vars_g:
                ctx.add_hard_constraint(sum(vars_g) == 1, f"one_seat_{g.id}")
        for s_id in seat_ids:
            vars_s = [ctx.x_seat[(g.id, s_id)] for g in ctx.guests if (g.id, s_id) in ctx.x_seat]
            if vars_s:
                ctx.add_hard_constraint(sum(vars_s) <= 1, f"seat_cap_{s_id}")


class AccessibilityAndForbiddenSeatRule(ConstraintRule):
    name = "accessibility_and_forbidden_seat"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        for (g_id, s_id), var in ctx.x_seat.items():
            guest = ctx.guests_by_id[g_id]
            seat = ctx.geometry.seats_by_id[s_id]
            if not is_seat_compatible_with_guest(guest, seat):
                ctx.add_hard_constraint(var == 0, f"compat_{g_id}_{s_id}")


class LockedSeatRule(ConstraintRule):
    name = "locked_seat"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        for g in ctx.guests:
            if g.locked_seat_id and (g.id, g.locked_seat_id) in ctx.x_seat:
                ctx.add_hard_constraint(ctx.x_seat[(g.id, g.locked_seat_id)] == 1, f"lock_seat_{g.id}")


class InfantAdjacentToGuardianSeatRule(ConstraintRule):
    """At the seat level, an infant/toddler must sit in a seat adjacent to their mother/guardian."""

    name = "infant_adjacent_to_guardian_seat"
    is_hard = True

    def apply(self, ctx: ConstraintContext) -> None:
        pairs: set[tuple[str, str]] = set()
        for g in ctx.guests:
            if g.age_group == AgeGroup.INFANT_TODDLER and g.guardian_id and g.guardian_id in ctx.guests_by_id:
                pairs.add((g.id, g.guardian_id))
        for rel in ctx.relationships:
            if rel.rel_type == RelationshipType.GUARDIAN_CHILD:
                if rel.guest_a in ctx.guests_by_id and rel.guest_b in ctx.guests_by_id:
                    pairs.add((rel.guest_a, rel.guest_b))

        for child_id, guard_id in pairs:
            child_seats = [s_id for (g_id, s_id) in ctx.x_seat if g_id == child_id]
            guard_seats = [s_id for (g_id, s_id) in ctx.x_seat if g_id == guard_id]
            if not child_seats or not guard_seats:
                continue
            for cs in child_seats:
                adj = ctx.geometry.adjacent_seats.get(cs, set())
                adj_guard_vars = [
                    ctx.x_seat[(guard_id, gs)] for gs in guard_seats if gs in adj
                ]
                # If child sits at cs, guardian MUST sit at one of the adjacent seats
                ctx.add_hard_constraint(
                    sum(adj_guard_vars) >= ctx.x_seat[(child_id, cs)],
                    f"adj_guardian_{child_id}_{guard_id}_{cs}",
                )


class WomanizerSafetySeatRule(ConstraintRule):
    """Enforce zero women within safety radius (3.5m) of a drunk/womanizer-risk guest, even behind his chair."""

    name = "womanizer_safety_seat"
    is_hard = True
    safety_radius_m: float = 3.5

    def apply(self, ctx: ConstraintContext) -> None:
        risk_guests = [g for g in ctx.guests if g.is_womanizer_risk]
        if not risk_guests:
            return
        female_ids = {g.id for g in ctx.guests if g.gender == Gender.FEMALE}
        if not female_ids:
            return

        # Pre-index x_seat by seat_id for fast lookup
        seat_female_vars: dict[str, list] = {}
        for (g_id, s_id), var in ctx.x_seat.items():
            if g_id in female_ids:
                seat_female_vars.setdefault(s_id, []).append(var)

        for rg in risk_guests:
            rg_seats = [s_id for (g_id, s_id) in ctx.x_seat if g_id == rg.id]
            for s1 in rg_seats:
                nearby = ctx.geometry.seats_within_radius(s1, self.safety_radius_m)
                for s2 in nearby:
                    for fvar in seat_female_vars.get(s2, []):
                        ctx.add_hard_constraint(
                            ctx.x_seat[(rg.id, s1)] + fvar <= 1,
                            f"wom_safe_{rg.id}_{s1}_{s2}",
                        )


DEFAULT_HARD_TABLE_RULES: list[ConstraintRule] = [
    ExactlyOneTableRule(),
    TableCapacityRule(),
    TableAccessibleCapacityRule(),
    LockedTableRule(),
    TableExclusivityRule(),
    InfantWithGuardianTableRule(),
    DoNotSitTogetherTableRule(),
    WomanizerSafetyTableRule(),
]

DEFAULT_HARD_SEAT_RULES: list[ConstraintRule] = [
    ExactlyOneSeatRule(),
    AccessibilityAndForbiddenSeatRule(),
    LockedSeatRule(),
    InfantAdjacentToGuardianSeatRule(),
    WomanizerSafetySeatRule(),
]
