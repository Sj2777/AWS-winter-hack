"""PlanGenerator protocol, Phase 1 stub, and Google OR-Tools CP-SAT solver."""

from __future__ import annotations

import math
import os
import re
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Protocol

from ortools.sat.python import cp_model

from app.domain.models import Plan, PlanAssignment, PlanStats
from app.errors import PlanGenerationUnavailableError


class PlanGenerator(Protocol):
    """Solver interface for generating seating plans from a problem dict."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        """Generate a seating plan from a problem-builder dict."""
        ...


class NotAvailableGenerator:
    """Phase 1 PlanGenerator stub that raises 501 plan_generation_unavailable."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        raise PlanGenerationUnavailableError()


@dataclass(frozen=True)
class _SolverGuest:
    member_id: str
    family_idx: int
    age: int
    is_senior: bool
    uncertain: bool
    wheelchair: bool
    gender: str | None
    community: str | None
    languages: frozenset[str]
    is_cousin: bool
    is_womenizer: bool
    family_side: str | None


@dataclass(frozen=True)
class _SolverTable:
    table_id: str
    seats: int
    tags: frozenset[str]
    pos_x: float | None
    pos_y: float | None


_DEFAULT_TIME_LIMIT_SEC = 15.0
_MAX_TIME_LIMIT_SEC = 20.0

_SPLIT_RE = re.compile(r"[,;/|]+")

_W_UNSEATED = 1_000_000
_W_DISPUTE_NEIGHBOR = 1_500
_W_DISPUTE_DIST = 25
_W_LANG_ISOLATED = 80
_W_FAMILY_SPLIT = 3000
_W_COMMUNITY_SPREAD = 35
_W_LANG_SPREAD = 15


def _resolve_time_limit_sec(params: dict[str, Any]) -> float:
    """Resolve solver time limit from SOLVER_TIME_LIMIT_SEC env var (default 15s, max 20s)."""
    env_raw = os.environ.get("SOLVER_TIME_LIMIT_SEC")
    env_limit = _DEFAULT_TIME_LIMIT_SEC
    if env_raw:
        try:
            env_limit = float(env_raw)
        except ValueError:
            env_limit = _DEFAULT_TIME_LIMIT_SEC
    env_limit = min(max(1.0, env_limit), _MAX_TIME_LIMIT_SEC)
    requested = params.get("timeLimitSec")
    if requested is not None:
        return min(max(1.0, float(requested)), env_limit)
    return env_limit


def _normalize_gender(raw: Any) -> str | None:
    if isinstance(raw, str):
        norm = raw.strip().lower()
        if norm in {"f", "female", "woman", "girl"}:
            return "female"
        if norm in {"m", "male", "man", "boy"}:
            return "male"
        if norm in {"other", "non-binary", "nonbinary", "nb"}:
            return "other"

    # Gender is optional. Names and family titles are not reliable indicators.
    return None


def _extract_languages(member: dict[str, Any]) -> frozenset[str]:
    raw = member.get("languages")
    if raw is None:
        raw = member.get("language")
    if raw is None:
        return frozenset()
    parts: list[str] = []
    if isinstance(raw, str):
        parts = _SPLIT_RE.split(raw)
    elif isinstance(raw, (list, tuple, set)):
        for item in raw:
            if isinstance(item, str):
                parts.extend(_SPLIT_RE.split(item))
    return frozenset(p.strip().lower() for p in parts if p.strip())


def _extract_traits(member: dict[str, Any]) -> set[str]:
    traits: set[str] = set()
    for key in ("traits", "tags"):
        raw = member.get(key)
        if isinstance(raw, str):
            traits.update(p.strip().lower() for p in _SPLIT_RE.split(raw) if p.strip())
        elif isinstance(raw, (list, tuple, set)):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    traits.add(item.strip().lower())
    return traits


def _extract_community(member: dict[str, Any], family_name: str) -> str | None:
    raw = member.get("community")
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower()
    return None


def _extract_family_side(member: dict[str, Any], family_name: str) -> str | None:
    raw = member.get("familySide") or member.get("family_side")
    if isinstance(raw, str) and raw.strip():
        norm = raw.strip().lower()
        if norm in {"bride", "groom", "bridegroom"}:
            return "groom" if norm == "bridegroom" else norm
    fam_lower = family_name.strip().lower()
    if fam_lower.startswith("bride"):
        return "bride"
    if fam_lower.startswith("groom"):
        return "groom"
    return None


def _compute_table_layout(
    tables: list[_SolverTable],
) -> tuple[list[tuple[int, int]], list[set[int]], int]:
    """Use saved positions or the default wedding hall layout for distance rules."""
    columns = [405, 519, 634, 907, 1022, 1134]
    rows = max(4, math.ceil(len(tables) / len(columns)))
    points: list[tuple[float, float]] = []
    for i, table in enumerate(tables):
        if table.pos_x is not None and table.pos_y is not None:
            points.append((table.pos_x, table.pos_y))
        else:
            points.append((
                columns[i % len(columns)] / 1536,
                (369 + (i // len(columns)) * (322 / (rows - 1))) / 1024,
            ))

    coords = [(round(x * 100), round(y * 100)) for x, y in points]
    neighbors: list[set[int]] = [set() for _ in tables]
    max_manhattan = 0
    for i in range(len(tables)):
        for j in range(i + 1, len(tables)):
            # The reference hall is 30 m wide and 20 m deep. Treat tables
            # within roughly 3.2 m as neighbors, including diagonal seats.
            distance = math.hypot((points[i][0] - points[j][0]) * 1.5, points[i][1] - points[j][1])
            if distance <= 0.16:
                neighbors[i].add(j)
                neighbors[j].add(i)
            max_manhattan = max(
                max_manhattan,
                abs(coords[i][0] - coords[j][0]) + abs(coords[i][1] - coords[j][1]),
            )
    return coords, neighbors, max_manhattan


def _build_greedy_assignment(
    guests: list[_SolverGuest],
    tables: list[_SolverTable],
    coords: list[tuple[int, int]],
    neighbors: list[set[int]],
    dispute_adj: dict[int, set[int]],
) -> list[int | None]:
    """Build a fast feasible greedy assignment for CP-SAT warm-start hints."""
    num_guests = len(guests)
    num_tables = len(tables)
    assigned: list[int | None] = [None] * num_guests
    remaining_seats = [t.seats for t in tables]
    table_guests: list[list[int]] = [[] for _ in range(num_tables)]
    table_has_woman = [False] * num_tables
    table_has_womenizer = [False] * num_tables

    def _priority(g: int) -> tuple[int, int, int, int, int]:
        guest = guests[g]
        return (
            0 if guest.wheelchair else 1,
            0 if guest.is_womenizer else 1,
            0 if g in dispute_adj else 1,
            0 if guest.is_senior else 1,
            guest.family_idx,
        )

    order = sorted(range(num_guests), key=_priority)

    for g in order:
        guest = guests[g]
        best_t: int | None = None
        best_score: tuple[float, ...] | None = None

        for t in range(num_tables):
            if remaining_seats[t] <= 0:
                continue
            members_t = table_guests[t]
            if guest.wheelchair and "accessible" not in tables[t].tags:
                continue
            if guest.is_senior and "warm" not in tables[t].tags:
                continue
            # Hard keep_apart / dispute check
            if any(other in dispute_adj.get(g, ()) for other in members_t):
                continue

            table = tables[t]
            nearby = {t} | neighbors[t]
            if guest.is_womenizer and any(table_has_woman[j] for j in nearby):
                continue
            if not guest.is_womenizer and guest.gender in {"female", None} and any(
                table_has_womenizer[j] for j in nearby
            ):
                continue

            disp_pen = 0
            for other in dispute_adj.get(g, ()):
                ot = assigned[other]
                if ot is not None:
                    if ot in neighbors[t]:
                        disp_pen += _W_DISPUTE_NEIGHBOR
                    d_man = abs(coords[t][0] - coords[ot][0]) + abs(
                        coords[t][1] - coords[ot][1]
                    )
                    disp_pen -= d_man * 10

            # Negative bonuses for similarity & family/neighbour cohesion
            same_fam = sum(
                1 for o in members_t if guests[o].family_idx == guest.family_idx
            )
            same_comm = (
                sum(1 for o in members_t if guests[o].community == guest.community)
                if guest.community
                else 0
            )
            same_lang = (
                sum(1 for o in members_t if guests[o].languages & guest.languages)
                if guest.languages
                else 0
            )
            same_cousin = (
                sum(1 for o in members_t if guests[o].is_cousin)
                if guest.is_cousin
                else 0
            )

            # Neighbouring table bonus for senior's family
            neigh_fam = 0
            for nt in neighbors[t]:
                if any(guests[o].family_idx == guest.family_idx for o in table_guests[nt]):
                    neigh_fam += 1

            # Avoid wasting warm/accessible tables on guests who don't need them if plenty of other seats exist
            tag_waste = 0
            if not guest.wheelchair and "accessible" in table.tags:
                tag_waste += 5
            if not guest.is_senior and "warm" in table.tags:
                tag_waste += 2

            score = (
                float(disp_pen + tag_waste),
                float(-same_fam * 100 - neigh_fam * 40 - same_comm * 35 - same_lang * 25 - same_cousin * 20),
                float(t),
            )
            if best_score is None or score < best_score:
                best_score = score
                best_t = t

        if best_t is not None:
            assigned[g] = best_t
            remaining_seats[best_t] -= 1
            table_guests[best_t].append(g)
            if not guest.is_womenizer and guest.gender in {"female", None}:
                table_has_woman[best_t] = True
            if guest.is_womenizer:
                table_has_womenizer[best_t] = True

    return assigned


class OrToolsCpSatPlanGenerator:
    """Google OR-Tools CP-SAT seating solver adapting ProblemInput to Plan."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        started = time.perf_counter()

        event_id = str(problem.get("eventId") or "e_000000")
        based_on_revision = int(problem.get("revision") or 0)
        version = int(problem.get("version") or 1)
        settings = problem.get("settings") or {}
        params = problem.get("params") or {}
        senior_age = int(settings.get("seniorAge") or 60)
        time_limit_sec = _resolve_time_limit_sec(params)
        seed = int(params.get("seed") or 42)

        # Collect any constraint-flagged womenizer IDs first
        womenizer_constraint_ids: set[str] = set()
        for c in problem.get("constraints") or []:
            if c.get("type") in {"womenizer", "keep_away_from_women"}:
                for mid in c.get("memberIds") or []:
                    womenizer_constraint_ids.add(str(mid))

        # Adapt families/members -> solver guests
        guests: list[_SolverGuest] = []
        family_member_indices: list[list[int]] = []
        member_idx_by_id: dict[str, int] = {}

        for fam_idx, fam in enumerate(problem.get("families") or []):
            fam_name = str(fam.get("name") or "")
            members_in_fam: list[int] = []
            for m in fam.get("members") or []:
                g_idx = len(guests)
                member_id = str(m["id"])
                name = str(m.get("name") or "")
                age = int(m.get("age", 30))
                relation = str(m.get("relation") or m.get("role") or "").strip().lower()
                traits = _extract_traits(m)

                is_womenizer = bool(
                    m.get("womenizer")
                    or m.get("isWomenizer")
                    or m.get("is_womenizer")
                    or member_id in womenizer_constraint_ids
                    or traits & {"womenizer", "womanizer", "keep_away_from_women"}
                )
                is_cousin = bool(
                    m.get("cousin")
                    or m.get("isCousin")
                    or m.get("is_cousin")
                    or "cousin" in relation
                    or any("cousin" in t for t in traits)
                    or "cousin" in name.lower()
                )

                guests.append(
                    _SolverGuest(
                        member_id=member_id,
                        family_idx=-g_idx - 1 if re.match(r"^(bride|groom) · ", fam_name, re.I) else fam_idx,
                        age=age,
                        is_senior=age >= senior_age,
                        uncertain=bool(m.get("uncertain", False)),
                        wheelchair=bool(m.get("wheelchair", False)),
                        gender=_normalize_gender(m.get("gender") or m.get("sex")),
                        community=_extract_community(m, fam_name),
                        languages=_extract_languages(m),
                        is_cousin=is_cousin,
                        is_womenizer=is_womenizer,
                        family_side=_extract_family_side(m, fam_name),
                    )
                )
                member_idx_by_id[member_id] = g_idx
                members_in_fam.append(g_idx)
            # Older imports grouped guests by side and community under these names.
            # Those buckets do not establish a family relationship.
            if members_in_fam and not re.match(r"^(bride|groom) · ", fam_name, re.I):
                family_member_indices.append(members_in_fam)

        # Adapt tables -> solver tables with seat capacity and position
        tables: list[_SolverTable] = []
        for t in problem.get("tables") or []:
            pos = t.get("position")
            pos_x = float(pos["x"]) if isinstance(pos, dict) and "x" in pos else None
            pos_y = float(pos["y"]) if isinstance(pos, dict) and "y" in pos else None
            tables.append(
                _SolverTable(
                    table_id=str(t["id"]),
                    seats=int(t.get("seats", 8)),
                    tags=frozenset(t.get("tags") or []),
                    pos_x=pos_x,
                    pos_y=pos_y,
                )
            )

        if not guests or not tables:
            unseated = [g.member_id for g in guests]
            solve_ms = max(1, int((time.perf_counter() - started) * 1000))
            return Plan(
                id=f"p_{secrets.token_hex(4)}",
                eventId=event_id,
                version=version,
                basedOnRevision=based_on_revision,
                stale=False,
                assignments=[],
                unseated=unseated,
                stats=PlanStats(
                    status="infeasible" if unseated else "optimal",
                    objective=float(len(unseated) * _W_UNSEATED),
                    solveMs=solve_ms,
                    notes=(
                        "No tables available for guests."
                        if unseated
                        else "No guests to seat."
                    ),
                ),
            )

        model = cp_model.CpModel()
        num_guests = len(guests)
        num_tables = len(tables)
        coords, neighbors, max_manhattan = _compute_table_layout(tables)

        x = [
            [model.new_bool_var(f"x_{g}_{t}") for t in range(num_tables)]
            for g in range(num_guests)
        ]
        unseated_vars = [model.new_bool_var(f"u_{g}") for g in range(num_guests)]

        # 1. Each guest is seated at exactly one table or marked unseated
        for g in range(num_guests):
            model.add(sum(x[g][t] for t in range(num_tables)) + unseated_vars[g] == 1)

        # 2. Table seat capacity
        for t in range(num_tables):
            model.add(sum(x[g][t] for g in range(num_guests)) <= tables[t].seats)

        objective_terms: list[cp_model.LinearExpr] = []

        # 3. Hard keep_apart / dispute constraints + distance enforcement across tables
        dispute_pairs: set[tuple[int, int]] = set()
        for c in problem.get("constraints") or []:
            if c.get("type") in {"keep_apart", "dispute"}:
                pair = c.get("memberIds") or []
                if len(pair) == 2:
                    a_id, b_id = str(pair[0]), str(pair[1])
                    if a_id in member_idx_by_id and b_id in member_idx_by_id:
                        ga = member_idx_by_id[a_id]
                        gb = member_idx_by_id[b_id]
                        if ga != gb:
                            dispute_pairs.add((min(ga, gb), max(ga, gb)))

        guest_coord_cache: dict[int, tuple[cp_model.LinearExpr, cp_model.LinearExpr]] = {}

        def _guest_coords(g_idx: int) -> tuple[cp_model.LinearExpr, cp_model.LinearExpr]:
            if g_idx not in guest_coord_cache:
                gx = sum(coords[t][0] * x[g_idx][t] for t in range(num_tables))
                gy = sum(coords[t][1] * x[g_idx][t] for t in range(num_tables))
                guest_coord_cache[g_idx] = (gx, gy)
            return guest_coord_cache[g_idx]

        for p_idx, (ga, gb) in enumerate(sorted(dispute_pairs)):
            for t in range(num_tables):
                model.add(x[ga][t] + x[gb][t] <= 1)

            if num_tables >= 2:
                for t1 in range(num_tables):
                    if neighbors[t1]:
                        adj_pen = model.new_bool_var(f"disp_adj_{p_idx}_{t1}")
                        model.add(
                            x[ga][t1] + sum(x[gb][t2] for t2 in neighbors[t1]) - 1 <= adj_pen
                        )
                        objective_terms.append(_W_DISPUTE_NEIGHBOR * adj_pen)

                if max_manhattan > 0:
                    gx_a, gy_a = _guest_coords(ga)
                    gx_b, gy_b = _guest_coords(gb)
                    dx = model.new_int_var(0, 100, f"disp_dx_{p_idx}")
                    dy = model.new_int_var(0, 100, f"disp_dy_{p_idx}")
                    model.add_abs_equality(dx, gx_a - gx_b)
                    model.add_abs_equality(dy, gy_a - gy_b)
                    d_target = max(1, round(0.75 * max_manhattan))
                    shortfall = model.new_int_var(0, d_target, f"disp_short_{p_idx}")
                    model.add(
                        shortfall
                        >= d_target * (1 - unseated_vars[ga] - unseated_vars[gb]) - (dx + dy)
                    )
                    objective_terms.append(_W_DISPUTE_DIST * shortfall)

        # 4. Explicit separation requests prohibit sharing or neighboring tables.
        # Guests without a recorded gender are protected conservatively.
        protected = [
            g for g, guest in enumerate(guests)
            if guest.gender in {"female", None} and not guest.is_womenizer
        ]
        separated = [g for g, guest in enumerate(guests) if guest.is_womenizer]
        if protected and separated:
            has_protected = [model.new_bool_var(f"protected_{t}") for t in range(num_tables)]
            for t in range(num_tables):
                model.add_max_equality(has_protected[t], [x[g][t] for g in protected])

            for t in range(num_tables):
                for other in {t} | neighbors[t]:
                    for g in separated:
                        model.add(x[g][t] + has_protected[other] <= 1)

                # Prefer greater distance from the nearest protected table.
                distances = [
                    round(math.hypot((coords[t][0] - coords[j][0]) * 1.5,
                                     coords[t][1] - coords[j][1]))
                    for j in range(num_tables)
                ]
                nearest = model.new_int_var(0, 200, f"nearest_protected_{t}")
                model.add_min_equality(nearest, [
                    200 - (200 - min(200, distances[j])) * has_protected[j]
                    for j in range(num_tables)
                ])
                for g in separated:
                    short = model.new_int_var(0, 50, f"separation_short_{g}_{t}")
                    model.add(short >= 50 - nearest - 200 * (1 - x[g][t]))
                    objective_terms.append(25 * short)

        # 5. Warmth and wheelchair access are requirements for any assigned seat.
        # An unmet requirement leaves the guest unseated for the organiser to resolve.
        for g, guest in enumerate(guests):
            objective_terms.append(_W_UNSEATED * unseated_vars[g])
            if guest.wheelchair or guest.is_senior or guest.gender == "female":
                objective_terms.append(20_000 * unseated_vars[g])
            for t, table in enumerate(tables):
                if ((guest.wheelchair and "accessible" not in table.tags)
                    or (guest.is_senior and "warm" not in table.tags)):
                    model.add(x[g][t] == 0)

        # 6. Keep each recorded family together whenever a suitable table exists.
        # Families that cannot fit or have an explicit conflict may use nearby tables.
        grouped_families: list[list[int]] = []
        for f_idx, fam_members in enumerate(family_member_indices):
            if len(fam_members) <= 1:
                continue
            member_set = set(fam_members)
            has_conflict = any(a in member_set and b in member_set for a, b in dispute_pairs)
            has_conflict |= any(guests[g].is_womenizer for g in fam_members) and any(
                guests[g].gender in {"female", None} and not guests[g].is_womenizer
                for g in fam_members
            )
            eligible = [
                t for t, table in enumerate(tables)
                if table.seats >= len(fam_members)
                and all(
                    (not guests[g].wheelchair or "accessible" in table.tags)
                    and (not guests[g].is_senior or "warm" in table.tags)
                    for g in fam_members
                )
            ]
            strict_group = bool(eligible) and not has_conflict
            if strict_group:
                grouped_families.append(fam_members)

            used_tables = []
            for t in range(num_tables):
                used = model.new_bool_var(f"family_{f_idx}_{t}")
                model.add_max_equality(used, [x[g][t] for g in fam_members])
                used_tables.append(used)
                objective_terms.append(_W_FAMILY_SPLIT * used)
            if strict_group:
                model.add(sum(used_tables) <= 1)
            else:
                for senior in (g for g in fam_members if guests[g].is_senior):
                    for relative in fam_members:
                        if senior == relative or (min(senior, relative), max(senior, relative)) in dispute_pairs:
                            continue
                        if (guests[senior].is_womenizer and guests[relative].gender in {"female", None}) or (
                            guests[relative].is_womenizer and guests[senior].gender in {"female", None}
                        ):
                            continue
                        for t in range(num_tables):
                            far = [j for j in range(num_tables) if j != t and j not in neighbors[t]]
                            if far:
                                model.add(x[senior][t] + sum(x[relative][j] for j in far) <= 1)

            # Minimize the distance between family members when a split is necessary.
            min_x = model.new_int_var(0, 100, f"family_min_x_{f_idx}")
            max_x = model.new_int_var(0, 100, f"family_max_x_{f_idx}")
            min_y = model.new_int_var(0, 100, f"family_min_y_{f_idx}")
            max_y = model.new_int_var(0, 100, f"family_max_y_{f_idx}")
            for g in fam_members:
                gx, gy = _guest_coords(g)
                model.add(max_x >= gx)
                model.add(max_y >= gy)
                model.add(min_x <= gx + 100 * unseated_vars[g])
                model.add(min_y <= gy + 100 * unseated_vars[g])
            model.add(max_x >= min_x)
            model.add(max_y >= min_y)
            spread_weight = 12 if any(guests[g].is_senior for g in fam_members) else 4
            objective_terms.append(spread_weight * (max_x - min_x + max_y - min_y))

        def add_group_spread(members: list[int], label: str, weight: int) -> None:
            if len(members) < 2:
                return
            low_x = model.new_int_var(0, 100, f"{label}_low_x")
            high_x = model.new_int_var(0, 100, f"{label}_high_x")
            low_y = model.new_int_var(0, 100, f"{label}_low_y")
            high_y = model.new_int_var(0, 100, f"{label}_high_y")
            for g in members:
                gx, gy = _guest_coords(g)
                model.add(low_x <= gx + 100 * unseated_vars[g])
                model.add(low_y <= gy + 100 * unseated_vars[g])
                model.add(high_x >= gx)
                model.add(high_y >= gy)
            model.add(high_x >= low_x)
            model.add(high_y >= low_y)
            objective_terms.append(weight * (high_x - low_x + high_y - low_y))

        # 7. Prefer shared communities, languages and cousins on the same side.
        by_community: dict[str, list[int]] = defaultdict(list)
        by_language: dict[str, list[int]] = defaultdict(list)
        cousins_by_side: dict[str, list[int]] = defaultdict(list)

        for g, guest in enumerate(guests):
            if guest.community:
                by_community[guest.community].append(g)
            for lang in guest.languages:
                by_language[lang].append(g)
            if guest.is_cousin and guest.family_side:
                cousins_by_side[guest.family_side].append(g)

        for comm_idx, (_comm, members) in enumerate(by_community.items()):
            if len(members) < 2:
                continue
            add_group_spread(members, f"community_{comm_idx}", 3)
            for t in range(num_tables):
                comm_at_t = model.new_bool_var(f"comm_{comm_idx}_{t}")
                for g in members:
                    model.add(x[g][t] <= comm_at_t)
                model.add(
                    sum(x[g][t] for g in members)
                    <= min(len(members), tables[t].seats) * comm_at_t
                )
                objective_terms.append(_W_COMMUNITY_SPREAD * comm_at_t)

        lang_ge2: dict[str, list[cp_model.IntVar]] = {}
        for lang_idx, (lang, speakers) in enumerate(by_language.items()):
            if len(speakers) < 2:
                continue
            add_group_spread(speakers, f"language_{lang_idx}", 1)
            ge2_per_table: list[cp_model.IntVar] = []
            for t in range(num_tables):
                max_lang_t = min(len(speakers), tables[t].seats)
                l_cnt = sum(x[g][t] for g in speakers)

                lang_at_t = model.new_bool_var(f"lang_{lang_idx}_{t}")
                for g in speakers:
                    model.add(x[g][t] <= lang_at_t)
                model.add(l_cnt <= max_lang_t * lang_at_t)
                objective_terms.append(_W_LANG_SPREAD * lang_at_t)

                ge2 = model.new_bool_var(f"lge2_{lang_idx}_{t}")
                model.add(l_cnt >= 2 * ge2)
                ge2_per_table.append(ge2)
            lang_ge2[lang] = ge2_per_table

        for g, guest in enumerate(guests):
            shared_langs = [lang for lang in guest.languages if lang in lang_ge2]
            if not shared_langs:
                continue
            for t in range(num_tables):
                iso = model.new_bool_var(f"lang_iso_{g}_{t}")
                model.add(x[g][t] - sum(lang_ge2[lang][t] for lang in shared_langs) <= iso)
                objective_terms.append(_W_LANG_ISOLATED * iso)

        for side, cousins in cousins_by_side.items():
            if len(cousins) < 2:
                continue
            add_group_spread(cousins, f"cousins_{side}", 8)
            for t in range(num_tables):
                used = model.new_bool_var(f"cousins_{side}_{t}")
                model.add_max_equality(used, [x[g][t] for g in cousins])
                objective_terms.append(300 * used)

        # Warm-start hints so CP-SAT always begins from a strong feasible plan
        dispute_adj: dict[int, set[int]] = defaultdict(set)
        for ga, gb in dispute_pairs:
            dispute_adj[ga].add(gb)
            dispute_adj[gb].add(ga)

        greedy_tables = _build_greedy_assignment(
            guests, tables, coords, neighbors, dispute_adj
        )
        # Supply hints only when the greedy assignment respects every hard rule.
        hints_valid = all(len({greedy_tables[g] for g in group if greedy_tables[g] is not None}) <= 1
                          for group in grouped_families)
        for g, chosen_t in enumerate(greedy_tables):
            if chosen_t is not None and guests[g].is_womenizer:
                nearby = {chosen_t} | neighbors[chosen_t]
                if any(greedy_tables[p] in nearby for p in protected):
                    hints_valid = False
        for group in family_member_indices:
            for senior in (g for g in group if guests[g].is_senior):
                st = greedy_tables[senior]
                if st is None:
                    continue
                for relative in group:
                    rt = greedy_tables[relative]
                    pair = (min(senior, relative), max(senior, relative))
                    if rt is not None and rt != st and rt not in neighbors[st] and pair not in dispute_pairs:
                        hints_valid = False
        for g, chosen_t in enumerate(greedy_tables if hints_valid else []):
            if chosen_t is None:
                model.add_hint(unseated_vars[g], 1)
                for t in range(num_tables):
                    model.add_hint(x[g][t], 0)
            else:
                model.add_hint(unseated_vars[g], 0)
                for t in range(num_tables):
                    model.add_hint(x[g][t], 1 if t == chosen_t else 0)

        model.minimize(sum(objective_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(1.0, time_limit_sec)
        solver.parameters.random_seed = seed
        solver.parameters.num_workers = min(4, max(1, os.cpu_count() or 1))
        solve_status = solver.solve(model)

        assignments: list[PlanAssignment] = []
        unseated: list[str] = []

        if solve_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for g, guest in enumerate(guests):
                if solver.value(unseated_vars[g]) == 1:
                    unseated.append(guest.member_id)
                else:
                    for t, table in enumerate(tables):
                        if solver.value(x[g][t]) == 1:
                            assignments.append(
                                PlanAssignment(
                                    memberId=guest.member_id,
                                    tableId=table.table_id,
                                    tentative=guest.uncertain,
                                )
                            )
                            break
            status_str = (
                "infeasible"
                if unseated
                else ("optimal" if solve_status == cp_model.OPTIMAL else "feasible")
            )
            objective_val = round(float(solver.objective_value), 2)
        else:
            unseated = [g.member_id for g in guests]
            status_str = "infeasible"
            objective_val = float(len(guests) * _W_UNSEATED)

        solve_ms = max(1, int((time.perf_counter() - started) * 1000))
        notes = (
            f"CP-SAT ({status_str}): seated {len(assignments)} guest(s) across {num_tables} table(s)."
            + (
                " Stopped at time limit with best feasible plan."
                if solve_status == cp_model.FEASIBLE
                else ""
            )
            + (f" {len(unseated)} unseated." if unseated else "")
        )
        if unseated:
            unseated_ids = set(unseated)
            missing_warm = sum(g.is_senior and g.member_id in unseated_ids for g in guests)
            missing_access = sum(g.wheelchair and g.member_id in unseated_ids for g in guests)
            if missing_warm or missing_access:
                notes += (
                    f" Unseated guests include {missing_warm} seniors and {missing_access} wheelchair users."
                    " Check warm and accessible seat capacity, including tables with both tags."
                )
            if any(g.is_womenizer and g.member_id in unseated_ids for g in guests):
                notes += " A guest with a separation request could not be seated safely."

        return Plan(
            id=f"p_{secrets.token_hex(4)}",
            eventId=event_id,
            version=version,
            basedOnRevision=based_on_revision,
            stale=False,
            assignments=assignments,
            unseated=unseated,
            stats=PlanStats(
                status=status_str,
                objective=objective_val,
                solveMs=solve_ms,
                notes=notes,
            ),
        )
