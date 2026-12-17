"""Soft constraints and preference objectives for Indian Wedding (Shaadi) seating."""

from __future__ import annotations

from collections import defaultdict
from shaadi_seating.constraints.base import ConstraintContext, ConstraintRule
from shaadi_seating.models import (
    AgeGroup,
    Gender,
    RelationshipType,
    SeatFeature,
)


def _add_same_table_reward(
    ctx: ConstraintContext,
    a: str,
    b: str,
    weight: int,
    category: str,
    prefer_together: bool = True,
) -> None:
    """Linearized same-table indicator for pair (a, b) using half-relaxation."""
    if weight <= 0 or a not in ctx.guests_by_id or b not in ctx.guests_by_id:
        return
    table_ids = list(ctx.geometry.tables_by_id.keys())
    z_vars = []
    for t_id in table_ids:
        xa = ctx.x_table.get((a, t_id))
        xb = ctx.x_table.get((b, t_id))
        if xa is None or xb is None:
            continue
        z = ctx.model.NewBoolVar(f"same_{category}_{a}_{b}_{t_id}")
        if prefer_together:
            # Maximizing z -> only upper bounds needed
            ctx.model.Add(z <= xa)
            ctx.model.Add(z <= xb)
        else:
            # Minimizing z -> only lower bound needed
            ctx.model.Add(z >= xa + xb - 1)
        z_vars.append(z)

    if z_vars:
        if prefer_together:
            ctx.add_objective_term(category, weight * sum(z_vars))
        else:
            ctx.add_objective_term(category, -weight * sum(z_vars))


class RelationshipClusterTableRule(ConstraintRule):
    """Spouses (together or apart), cousin clusters, and friend groups at table level."""

    name = "relationship_cluster_table"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights
        for rel in ctx.relationships:
            if rel.rel_type == RelationshipType.SPOUSE:
                if rel.prefer_together:
                    _add_same_table_reward(
                        ctx, rel.guest_a, rel.guest_b, w.spouse_together, "spouse_together", True
                    )
                else:
                    _add_same_table_reward(
                        ctx, rel.guest_a, rel.guest_b, w.spouse_apart_when_requested, "spouse_apart", False
                    )
            elif rel.rel_type == RelationshipType.COUSIN_GROUP:
                _add_same_table_reward(
                    ctx,
                    rel.guest_a,
                    rel.guest_b,
                    max(rel.weight, w.cousin_cluster),
                    "cousin_cluster",
                    True,
                )
            elif rel.rel_type == RelationshipType.FRIEND_GROUP:
                _add_same_table_reward(
                    ctx,
                    rel.guest_a,
                    rel.guest_b,
                    max(rel.weight, w.friend_cluster),
                    "friend_cluster",
                    True,
                )


class CulturalAffinityTableRule(ConstraintRule):
    """Group same-language and same-community guests in O(T * K) without O(N^2) blowup."""

    name = "cultural_affinity_table"
    is_hard = False

    def _apply_attribute_grouping(
        self,
        ctx: ConstraintContext,
        groups: dict[str, list[str]],
        weight: int,
        category: str,
    ) -> None:
        if weight <= 0:
            return
        table_ids = list(ctx.geometry.tables_by_id.keys())
        for attr_val, g_ids in groups.items():
            if len(g_ids) < 2:
                continue
            for t_id in table_ids:
                vars_in_t = [ctx.x_table[(gid, t_id)] for gid in g_ids if (gid, t_id) in ctx.x_table]
                if len(vars_in_t) < 2:
                    continue
                present = ctx.model.NewBoolVar(f"pres_{category}_{attr_val}_{t_id}")
                for v in vars_in_t:
                    ctx.model.Add(present >= v)
                # Reward = (count - present) -> 0 if 0 or 1 guest, (k - 1) if k guests sit together
                ctx.add_objective_term(category, weight * (sum(vars_in_t) - present))

    def apply(self, ctx: ConstraintContext) -> None:
        fam_groups: dict[str, list[str]] = defaultdict(list)
        lang_groups: dict[str, list[str]] = defaultdict(list)
        comm_groups: dict[str, list[str]] = defaultdict(list)
        for g in ctx.guests:
            if g.family_group_id:
                fam_groups[g.family_group_id].append(g.id)
            if g.languages:
                # Primary language for clustering
                lang_groups[g.languages[0]].append(g.id)
            if g.community:
                comm_groups[g.community].append(g.id)

        self._apply_attribute_grouping(ctx, fam_groups, ctx.weights.family_cluster, "family_cluster")
        self._apply_attribute_grouping(ctx, lang_groups, ctx.weights.same_language, "same_language")
        self._apply_attribute_grouping(ctx, comm_groups, ctx.weights.same_community, "same_community")


class ZoneAndProximityTableRule(ConstraintRule):
    """Elders near quiet/restrooms, early leavers near exit, VIP prestige, stage/buffet."""

    name = "zone_and_proximity_table"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights
        for g in ctx.guests:
            for t_id, table in ctx.geometry.tables_by_id.items():
                var = ctx.x_table.get((g.id, t_id))
                if var is None:
                    continue
                score = 0
                if g.age_group in (AgeGroup.ELDER, AgeGroup.SENIOR_ELDER):
                    score += w.elder_quiet_and_warm * table.quiet_score // 10
                    score += w.elder_near_restroom * table.near_restroom_score // 10
                if g.must_leave_early:
                    score += w.early_leaver_near_exit * table.near_exit_score // 10
                if g.prefer_near_stage:
                    score += w.stage_proximity * table.near_stage_score // 10
                if g.prefer_near_buffet:
                    score += w.buffet_proximity * table.near_buffet_score // 10
                if g.is_vip or g.vip_tier > 0:
                    tier = max(1, g.vip_tier)
                    score += w.vip_prestige * tier * table.prestige_score // 10
                if g.medically_vulnerable:
                    # Prefer quieter tables away from heavy buffet traffic
                    score += w.medically_vulnerable_buffer * table.quiet_score // 10

                if score != 0:
                    ctx.add_objective_term("zone_proximity", score * var)


class AlcoholVsConservativeRule(ConstraintRule):
    """Keep alcohol-consuming guests separate from conservative elders at the same table."""

    name = "alcohol_vs_conservative"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights.alcohol_vs_conservative
        if w <= 0:
            return
        alc_guests = [g.id for g in ctx.guests if g.alcohol_consumer]
        cons_guests = [g.id for g in ctx.guests if g.conservative_elder]
        if not alc_guests or not cons_guests:
            return

        for t_id in ctx.geometry.tables_by_id:
            alc_vars = [ctx.x_table[(gid, t_id)] for gid in alc_guests if (gid, t_id) in ctx.x_table]
            cons_vars = [ctx.x_table[(gid, t_id)] for gid in cons_guests if (gid, t_id) in ctx.x_table]
            if not alc_vars or not cons_vars:
                continue

            has_alc = ctx.model.NewBoolVar(f"has_alc_{t_id}")
            has_cons = ctx.model.NewBoolVar(f"has_cons_{t_id}")
            clash = ctx.model.NewBoolVar(f"alc_cons_clash_{t_id}")

            for v in alc_vars:
                ctx.model.Add(has_alc >= v)
            for v in cons_vars:
                ctx.model.Add(has_cons >= v)
            ctx.model.Add(clash >= has_alc + has_cons - 1)
            ctx.add_objective_term("alcohol_vs_conservative", -w * clash)


class HierarchyRespectTableRule(ConstraintRule):
    """Ensure elder A is not placed at a lower-prestige table than B when HIERARCHY_ABOVE holds."""

    name = "hierarchy_respect_table"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights.hierarchy_respect
        if w <= 0:
            return
        table_ids = list(ctx.geometry.tables_by_id.keys())
        for rel in ctx.relationships:
            if rel.rel_type != RelationshipType.HIERARCHY_ABOVE:
                continue
            a, b = rel.guest_a, rel.guest_b
            if a not in ctx.guests_by_id or b not in ctx.guests_by_id:
                continue
            pres_a = sum(
                ctx.geometry.tables_by_id[t].prestige_score * ctx.x_table[(a, t)]
                for t in table_ids
                if (a, t) in ctx.x_table
            )
            pres_b = sum(
                ctx.geometry.tables_by_id[t].prestige_score * ctx.x_table[(b, t)]
                for t in table_ids
                if (b, t) in ctx.x_table
            )
            deficit = ctx.model.NewIntVar(0, 10, f"hier_def_{a}_{b}")
            ctx.model.Add(deficit >= pres_b - pres_a)
            ctx.add_objective_term("hierarchy_respect", -w * deficit)


class GenderPreferenceTableRule(ConstraintRule):
    """Soft preference for all-ladies or all-gents tables for guests who request it."""

    name = "gender_preference_table"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights.gender_table_preference
        if w <= 0:
            return
        ladies_pref = [g.id for g in ctx.guests if g.prefer_all_ladies]
        gents_pref = [g.id for g in ctx.guests if g.prefer_all_gents]
        males = [g.id for g in ctx.guests if g.gender == Gender.MALE and g.age_group != AgeGroup.INFANT_TODDLER]
        females = [g.id for g in ctx.guests if g.gender == Gender.FEMALE]

        for t_id in ctx.geometry.tables_by_id:
            if ladies_pref and males:
                has_male = ctx.model.NewBoolVar(f"has_male_{t_id}")
                for m_id in males:
                    if (m_id, t_id) in ctx.x_table:
                        ctx.model.Add(has_male >= ctx.x_table[(m_id, t_id)])
                for l_id in ladies_pref:
                    if (l_id, t_id) in ctx.x_table:
                        clash = ctx.model.NewBoolVar(f"lady_clash_{l_id}_{t_id}")
                        ctx.model.Add(clash >= ctx.x_table[(l_id, t_id)] + has_male - 1)
                        ctx.add_objective_term("gender_preference", -w * clash)

            if gents_pref and females:
                has_female = ctx.model.NewBoolVar(f"has_female_{t_id}")
                for f_id in females:
                    if (f_id, t_id) in ctx.x_table:
                        ctx.model.Add(has_female >= ctx.x_table[(f_id, t_id)])
                for g_id in gents_pref:
                    if (g_id, t_id) in ctx.x_table:
                        clash = ctx.model.NewBoolVar(f"gent_clash_{g_id}_{t_id}")
                        ctx.model.Add(clash >= ctx.x_table[(g_id, t_id)] + has_female - 1)
                        ctx.add_objective_term("gender_preference", -w * clash)


class AgeBalanceTableRule(ConstraintRule):
    """Encourage visual/social age balance (avoid tables with only elders when mix is possible)."""

    name = "age_balance_table"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights.age_balance_penalty
        if w <= 0:
            return
        elders = [g.id for g in ctx.guests if g.age_group in (AgeGroup.ELDER, AgeGroup.SENIOR_ELDER)]
        non_elders = [
            g.id for g in ctx.guests if g.age_group in (AgeGroup.YOUNG_ADULT, AgeGroup.ADULT)
        ]
        if not elders or not non_elders:
            return

        for t_id, table in ctx.geometry.tables_by_id.items():
            e_vars = [ctx.x_table[(gid, t_id)] for gid in elders if (gid, t_id) in ctx.x_table]
            ne_vars = [ctx.x_table[(gid, t_id)] for gid in non_elders if (gid, t_id) in ctx.x_table]
            if not e_vars or not ne_vars:
                continue
            has_elder = ctx.model.NewBoolVar(f"bal_e_{t_id}")
            has_non_elder = ctx.model.NewBoolVar(f"bal_ne_{t_id}")
            for v in e_vars:
                ctx.model.Add(has_elder >= v)
            for v in ne_vars:
                ctx.model.Add(has_non_elder >= v)
            # Small bonus if a table has both elders and adults/young adults (unless capacity <= 4)
            if table.capacity >= 6:
                balanced = ctx.model.NewBoolVar(f"bal_mix_{t_id}")
                ctx.model.Add(balanced <= has_elder)
                ctx.model.Add(balanced <= has_non_elder)
                ctx.add_objective_term("age_balance", w * balanced)


# ---------------------------------------------------------------------------
# Stage 2: Seat-Level Soft Preferences
# ---------------------------------------------------------------------------

class SeatFeaturePreferenceRule(ConstraintRule):
    """Seat-level environmental preferences (AC vents, speakers, exit, stage, restroom)."""

    name = "seat_feature_preference"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights
        for (g_id, s_id), var in ctx.x_seat.items():
            g = ctx.guests_by_id[g_id]
            s = ctx.geometry.seats_by_id[s_id]
            score = 0
            if g.age_group in (AgeGroup.ELDER, AgeGroup.SENIOR_ELDER):
                if SeatFeature.NEAR_SPEAKER in s.features:
                    score -= w.elder_quiet_and_warm
                if SeatFeature.NEAR_AC_VENT in s.features:
                    score -= w.elder_quiet_and_warm
                if SeatFeature.HIGH_TRAFFIC in s.features:
                    score -= w.elder_quiet_and_warm // 2
                if SeatFeature.QUIET_ZONE in s.features:
                    score += w.elder_quiet_and_warm // 2
                if SeatFeature.NEAR_RESTROOM in s.features:
                    score += w.elder_near_restroom
            if g.must_leave_early and SeatFeature.NEAR_EXIT in s.features:
                score += w.early_leaver_near_exit
            if g.prefer_near_stage and SeatFeature.NEAR_STAGE in s.features:
                score += w.stage_proximity
            if g.prefer_near_buffet and SeatFeature.NEAR_BUFFET in s.features:
                score += w.buffet_proximity
            if (g.is_vip or g.vip_tier > 0) and SeatFeature.HIGH_PRESTIGE in s.features:
                score += w.vip_prestige

            if score != 0:
                ctx.add_objective_term("seat_features", score * var)


class AdjacentRelationshipSeatRule(ConstraintRule):
    """Reward spouses (with prefer_together=True), cousins, and friends for sitting in adjacent seats."""

    name = "adjacent_relationship_seat"
    is_hard = False

    def apply(self, ctx: ConstraintContext) -> None:
        w = ctx.weights.adjacent_seat_bonus
        if w <= 0:
            return
        for rel in ctx.relationships:
            if rel.rel_type == RelationshipType.SPOUSE and not rel.prefer_together:
                continue
            if rel.rel_type not in (
                RelationshipType.SPOUSE,
                RelationshipType.COUSIN_GROUP,
                RelationshipType.FRIEND_GROUP,
            ):
                continue
            a, b = rel.guest_a, rel.guest_b
            a_seats = [s_id for (g_id, s_id) in ctx.x_seat if g_id == a]
            b_seats = set(s_id for (g_id, s_id) in ctx.x_seat if g_id == b)
            if not a_seats or not b_seats:
                continue

            bonus = w * (3 if rel.rel_type == RelationshipType.SPOUSE else 1)
            for s1 in a_seats:
                for s2 in ctx.geometry.adjacent_seats.get(s1, set()):
                    if s2 in b_seats and (b, s2) in ctx.x_seat:
                        z = ctx.model.NewBoolVar(f"adj_{a}_{b}_{s1}_{s2}")
                        ctx.model.Add(z <= ctx.x_seat[(a, s1)])
                        ctx.model.Add(z <= ctx.x_seat[(b, s2)])
                        ctx.add_objective_term("adjacent_seats", bonus * z)


DEFAULT_SOFT_TABLE_RULES: list[ConstraintRule] = [
    RelationshipClusterTableRule(),
    CulturalAffinityTableRule(),
    ZoneAndProximityTableRule(),
    AlcoholVsConservativeRule(),
    HierarchyRespectTableRule(),
    GenderPreferenceTableRule(),
    AgeBalanceTableRule(),
]

DEFAULT_SOFT_SEAT_RULES: list[ConstraintRule] = [
    SeatFeaturePreferenceRule(),
    AdjacentRelationshipSeatRule(),
]
