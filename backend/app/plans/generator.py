"""PlanGenerator protocol, Phase 1 stub, and Google OR-Tools CP-SAT solver."""

from __future__ import annotations

import math
import os
import re
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Protocol

from ortools.sat.python import cp_model

from app.domain.models import Plan, PlanAssignment, PlanStats
from app.errors import (
    PlanGenerationUnavailableError,
    SeatingConstraintsError,
    SeatingSearchTimeoutError,
)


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
_W_FEUD_NEIGHBOR = 1_500
_W_FEUD_DIST = 25
_W_LANG_ISOLATED = 80
_W_FAMILY_SPLIT = 3000
_W_FAMILY_SINGLETON = 5000
_W_COMMUNITY_SPREAD = 35
_W_LANG_SPREAD = 15
_W_TABLE_USED = 8
_W_ONE_EMPTY_SEAT = 3
_W_SENIOR_COLD = 50_000
_W_ACCESS_MISSING = 100_000


def _table_eligible(guest: _SolverGuest, table: _SolverTable) -> bool:
    """Every chair can be assigned; accessibility is a strong preference."""
    return True


def _access_cost(guest: _SolverGuest, table: _SolverTable) -> int:
    if not guest.wheelchair or "accessible" in table.tags:
        return 0
    return (_W_ACCESS_MISSING * 7 // 10) if guest.uncertain else _W_ACCESS_MISSING


def _warmth_cost(guest: _SolverGuest, table: _SolverTable) -> int:
    if not guest.is_senior or "warm" in table.tags:
        return 0
    return (_W_SENIOR_COLD * 7 // 10) if guest.uncertain else _W_SENIOR_COLD


def _child_mothers(guests: list[_SolverGuest]) -> dict[int, list[int]]:
    """Find eligible women where a child's recorded family includes one."""
    women: dict[int, list[int]] = defaultdict(list)
    for g, guest in enumerate(guests):
        if guest.gender == "female" and guest.age > 20:
            women[guest.family_idx].append(g)
    return {
        g: women[guest.family_idx]
        for g, guest in enumerate(guests)
        if guest.age < 10 and women[guest.family_idx]
    }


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
    feud_adj: dict[int, set[int]],
    near_adj: dict[int, set[int]],
    strict_groups: list[list[int]],
    child_mothers: dict[int, list[int]],
) -> list[int | None]:
    """Build a deterministic assignment satisfying the model's hard seating rules."""
    assigned: list[int | None] = [None] * len(guests)
    occupants: list[list[int]] = [[] for _ in tables]
    family_tables: dict[int, set[int]] = defaultdict(set)
    group_members = {g for group in strict_groups for g in group}
    blocks = strict_groups + [[g] for g in range(len(guests)) if g not in group_members]

    mothers = {m for candidates in child_mothers.values() for m in candidates}

    def guest_priority(g: int) -> tuple[int, int, int, int, int]:
        guest = guests[g]
        role = 0 if g in mothers else 1 if g in child_mothers else 2
        return (role, not guest.wheelchair, not guest.is_senior, guest.uncertain, g)

    blocks.sort(key=lambda group: (
        min(guest_priority(g) for g in group), -len(group), min(group)
    ))
    # Revisit members who did not fit with their family on the first pass.
    blocks.extend([g] for g in sorted(range(len(guests)), key=guest_priority))

    for group in blocks:
        members = sorted((g for g in group if assigned[g] is None), key=guest_priority)
        if not members:
            continue
        warm_free = sum(t.seats - len(occupants[i]) for i, t in enumerate(tables) if "warm" in t.tags)
        access_free = sum(t.seats - len(occupants[i]) for i, t in enumerate(tables) if "accessible" in t.tags)
        warm_needed = sum(g.is_senior and not g.wheelchair and assigned[i] is None for i, g in enumerate(guests))
        access_needed = sum(g.wheelchair and assigned[i] is None for i, g in enumerate(guests))
        best: list[int] = []
        best_table: int | None = None
        best_score: tuple[float, ...] | None = None
        for t, table in enumerate(tables):
            room = table.seats - len(occupants[t])
            if room <= 0:
                continue
            nearby = {t} | neighbors[t]
            nearby_guests = [g for j in nearby for g in occupants[j]]
            staged: list[int] = []
            for g in members:
                guest = guests[g]
                if len(staged) >= room:
                    break
                if not _table_eligible(guest, table):
                    continue
                if g in child_mothers and not any(
                    assigned[m] == t or m in staged for m in child_mothers[g]
                ):
                    continue
                if any(assigned[o] == t for o in feud_adj.get(g, ())):
                    continue
                if any(assigned[o] is not None and assigned[o] not in nearby
                       for o in near_adj.get(g, ())):
                    continue
                if guest.is_womenizer and any(
                    not guests[o].is_womenizer and guests[o].gender in {"female", None}
                    for o in nearby_guests + staged
                ):
                    continue
                if not guest.is_womenizer and guest.gender in {"female", None} and any(
                    guests[o].is_womenizer for o in nearby_guests + staged
                ):
                    continue
                if any(o in feud_adj.get(g, ()) for o in staged):
                    continue
                staged.append(g)

            if not staged:
                continue
            existing = occupants[t]
            shared = sum(
                4 * (guests[g].family_idx == guests[o].family_idx)
                + 2 * bool(guests[g].community and guests[g].community == guests[o].community)
                + bool(guests[g].languages & guests[o].languages)
                for g in staged for o in existing
            )
            family_distance = sum(
                abs(coords[t][0] - coords[j][0]) + abs(coords[t][1] - coords[j][1])
                for g in staged for j in family_tables[guests[g].family_idx]
            )
            waste = sum(
                int(guests[g].wheelchair is False and "accessible" in table.tags)
                + int(guests[g].is_senior is False and "warm" in table.tags)
                for g in staged
            )
            score = (
                -len(staged),
                -sum(not guests[g].uncertain for g in staged),
                sum(_access_cost(guests[g], table) for g in staged),
                max(0, warm_needed - sum(guests[g].is_senior and not guests[g].wheelchair for g in staged)
                    - warm_free + (len(staged) if "warm" in table.tags else 0))
                + max(0, access_needed - sum(guests[g].wheelchair for g in staged if "accessible" in table.tags)
                      - access_free + (len(staged) if "accessible" in table.tags else 0)),
                sum(_warmth_cost(guests[g], table) for g in staged),
                family_distance,
                -shared,
                waste,
                int(not existing),
                room - len(staged),
                t,
            )
            if best_score is None or score < best_score:
                best_score, best_table, best = score, t, staged
        if best_table is not None:
            for g in best:
                assigned[g] = best_table
                occupants[best_table].append(g)
                family_tables[guests[g].family_idx].add(best_table)

    return assigned


def _valid_assignment(
    assigned: list[int | None],
    guests: list[_SolverGuest],
    tables: list[_SolverTable],
    neighbors: list[set[int]],
    feuds: set[tuple[int, int]],
    near_pairs: set[tuple[int, int]],
    child_mothers: dict[int, list[int]],
) -> bool:
    """Check every hard rule before using the greedy plan as a hint or fallback."""
    loads = [0] * len(tables)
    protected_tables: set[int] = set()
    separated_tables: set[int] = set()
    for g, t in enumerate(assigned):
        if t is None:
            continue
        guest, table = guests[g], tables[t]
        loads[t] += 1
        if loads[t] > table.seats or not _table_eligible(guest, table):
            return False
        if guest.is_womenizer:
            separated_tables.add(t)
        elif guest.gender in {"female", None}:
            protected_tables.add(t)
    for a, b in feuds:
        if assigned[a] is not None and assigned[a] == assigned[b]:
            return False
    for a, b in near_pairs:
        ta, tb = assigned[a], assigned[b]
        if ta is not None and tb is not None and ta != tb and tb not in neighbors[ta]:
            return False
    for child, mothers in child_mothers.items():
        if assigned[child] is not None and not any(assigned[m] == assigned[child] for m in mothers):
            return False
    return all(not (({t} | neighbors[t]) & protected_tables) for t in separated_tables)


def _unseated_reason(
    g: int,
    assigned: list[int | None],
    guests: list[_SolverGuest],
    tables: list[_SolverTable],
    neighbors: list[set[int]],
    feuds: set[tuple[int, int]],
    near_pairs: set[tuple[int, int]],
    child_mothers: dict[int, list[int]],
) -> str:
    """Explain why a guest cannot be added to the selected arrangement."""
    occupants = [[i for i, table in enumerate(assigned) if table == t] for t in range(len(tables))]
    free = [t for t, table in enumerate(tables) if len(occupants[t]) < table.seats]
    if not free:
        return "All chairs are occupied in this plan. Add chairs or change the guest list."
    blocked: set[str] = set()
    for t in free:
        reasons: set[str] = set()
        if g in child_mothers and not any(assigned[m] == t for m in child_mothers[g]):
            reasons.add("the recorded accompanying adult is seated elsewhere")
        for a, b in feuds:
            if g == a and assigned[b] == t or g == b and assigned[a] == t:
                reasons.add("a keep-apart request")
        for a, b in near_pairs:
            other = b if g == a else a if g == b else None
            if other is not None and assigned[other] is not None and assigned[other] not in ({t} | neighbors[t]):
                reasons.add("a required nearby family seat")
        for other_t in {t} | neighbors[t]:
            for other in occupants[other_t]:
                guest, peer = guests[g], guests[other]
                if (guest.is_womenizer and not peer.is_womenizer and peer.gender in {"female", None}
                    or peer.is_womenizer and not guest.is_womenizer and guest.gender in {"female", None}):
                    reasons.add("a separation request")
        if not reasons:
            return "The solver did not allocate an available chair in this arrangement. Review or regenerate the plan."
        blocked.update(reasons)
    return "Free chairs conflict with " + ", ".join(sorted(blocked)) + " in this arrangement."


def _assignment_score(
    assigned: list[int | None],
    guests: list[_SolverGuest],
    tables: list[_SolverTable],
    coords: list[tuple[int, int]],
    neighbors: list[set[int]],
    max_manhattan: int,
    families: list[list[int]],
    feuds: set[tuple[int, int]],
) -> int:
    """Evaluate the same seating costs for a greedy fallback plan."""
    score = 0
    occupants: list[list[int]] = [[] for _ in tables]
    for g, t in enumerate(assigned):
        guest = guests[g]
        if t is None:
            score += _W_UNSEATED + 10_000 * (not guest.uncertain)
            score += 20_000 * (guest.wheelchair or guest.is_senior or guest.gender == "female")
        else:
            occupants[t].append(g)
            score += _warmth_cost(guest, tables[t]) + _access_cost(guest, tables[t])
            if guest.uncertain:
                score += 3 * (int("accessible" in tables[t].tags and not guest.wheelchair)
                              + int("warm" in tables[t].tags and not guest.is_senior))
    for t, members in enumerate(occupants):
        score += _W_TABLE_USED * bool(members)
        score += _W_ONE_EMPTY_SEAT * (tables[t].seats > 1 and len(members) == tables[t].seats - 1)

    def span(members: list[int], x_weight: int = 1, y_weight: int = 1) -> int:
        points = [coords[assigned[g]] for g in members if assigned[g] is not None]  # type: ignore[index]
        if not points:
            return 0
        return (x_weight * (max(p[0] for p in points) - min(p[0] for p in points))
                + y_weight * (max(p[1] for p in points) - min(p[1] for p in points)))

    for family in families:
        if len(family) <= 1:
            continue
        counts: dict[int, int] = defaultdict(int)
        for g in family:
            if assigned[g] is not None:
                counts[assigned[g]] += 1  # type: ignore[index]
        score += _W_FAMILY_SPLIT * len(counts)
        score += _W_FAMILY_SINGLETON * sum(n == 1 for n in counts.values())
        score += (12 if any(guests[g].is_senior for g in family) else 4) * span(family, 3, 2)
        for a, b in combinations(family, 2):
            ta, tb = assigned[a], assigned[b]
            if ta is not None and tb is not None:
                score += 3 * abs(coords[ta][0] - coords[tb][0]) + 2 * abs(coords[ta][1] - coords[tb][1])

    for a, b in feuds:
        ta, tb = assigned[a], assigned[b]
        if ta is None or tb is None:
            continue
        score += 2 * _W_FEUD_NEIGHBOR * (ta == tb)
        score += _W_FEUD_NEIGHBOR * (tb in neighbors[ta])
        distance = abs(coords[ta][0] - coords[tb][0]) + abs(coords[ta][1] - coords[tb][1])
        if max_manhattan > 0:
            score += _W_FEUD_DIST * max(0, max(1, round(0.75 * max_manhattan)) - distance)

    protected_tables = {t for g, t in enumerate(assigned) if t is not None
                        and guests[g].gender in {"female", None} and not guests[g].is_womenizer}
    for g, t in enumerate(assigned):
        if t is not None and guests[g].is_womenizer and protected_tables:
            nearest = min(round(math.hypot((coords[t][0] - coords[j][0]) * 1.5,
                                           coords[t][1] - coords[j][1])) for j in protected_tables)
            score += 25 * max(0, 50 - nearest)

    communities: dict[str, list[int]] = defaultdict(list)
    languages: dict[str, list[int]] = defaultdict(list)
    cousins: dict[str, list[int]] = defaultdict(list)
    for g, guest in enumerate(guests):
        if guest.community:
            communities[guest.community].append(g)
        for lang in guest.languages:
            languages[lang].append(g)
        if guest.is_cousin and guest.family_side:
            cousins[guest.family_side].append(g)
    for members in communities.values():
        if len(members) > 1:
            score += 3 * span(members) + _W_COMMUNITY_SPREAD * len({assigned[g] for g in members} - {None})
    shared_languages = {lang: group for lang, group in languages.items() if len(group) > 1}
    for members in shared_languages.values():
        score += span(members) + _W_LANG_SPREAD * len({assigned[g] for g in members} - {None})
    for g, t in enumerate(assigned):
        shared = [shared_languages[lang] for lang in guests[g].languages if lang in shared_languages]
        if t is not None and shared and not any(sum(assigned[o] == t for o in group) >= 2 for group in shared):
            score += _W_LANG_ISOLATED
    for members in cousins.values():
        if len(members) > 1:
            score += 8 * span(members) + 300 * len({assigned[g] for g in members} - {None})
    return score


class OrToolsCpSatPlanGenerator:
    """Google OR-Tools CP-SAT seating solver adapting ProblemInput to Plan."""

    def generate(self, problem: dict[str, Any]) -> Plan:
        if "clusters" in problem:
            from .cluster_solver import solve_problem

            params = problem.get("params") or {}
            seed = int(params["seed"]) if params.get("seed") is not None else 1
            return solve_problem(problem, seed=seed)  # type: ignore[return-value]

        # legacy path to be removed in RS-6
        started = time.perf_counter()

        event_id = str(problem.get("eventId") or "e_000000")
        based_on_revision = int(problem.get("revision") or 0)
        version = int(problem.get("version") or 1)
        settings = problem.get("settings") or {}
        params = problem.get("params") or {}
        senior_age = int(settings.get("seniorAge") or 60)
        time_limit_sec = _resolve_time_limit_sec(params)
        seed = int(params["seed"]) if params.get("seed") is not None else 42

        # Collect any constraint-flagged womenizer IDs first
        womenizer_constraint_ids: set[str] = set()
        for c in problem.get("constraints") or []:
            if c.get("type") in {"womenizer", "keep_away_from_women"}:
                for mid in c.get("memberIds") or []:
                    womenizer_constraint_ids.add(str(mid))

        # Adapt families/members -> solver guests
        guests: list[_SolverGuest] = []
        guest_names: list[str] = []
        family_member_indices: list[list[int]] = []
        member_idx_by_id: dict[str, int] = {}

        for fam_idx, fam in enumerate(problem.get("families") or []):
            fam_name = str(fam.get("name") or "")
            members_in_fam: list[int] = []
            for m in fam.get("members") or []:
                member_id = str(m["id"])
                if member_id in member_idx_by_id:
                    continue
                g_idx = len(guests)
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
                guest_names.append(name)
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
                    seats=max(0, int(t.get("seats", 8))),
                    tags=frozenset(t.get("tags") or []),
                    pos_x=pos_x,
                    pos_y=pos_y,
                )
            )

        child_mothers = _child_mothers(guests)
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
                unseatedReasons={mid: "No tables or chairs are configured." for mid in unseated},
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
        total_seats = sum(table.seats for table in tables)
        require_all_seated = num_guests <= total_seats
        # Missing family information should not exclude a guest from the plan.
        # Pair children when an eligible family member is recorded.
        unverified_children = sum(
            guest.age < 10 and g not in child_mothers for g, guest in enumerate(guests)
        )
        accessible_seats = sum(table.seats for table in tables if "accessible" in table.tags)
        wheelchair_count = sum(guest.wheelchair for guest in guests)
        access_shortage = max(0, wheelchair_count - accessible_seats)
        coords, neighbors, max_manhattan = _compute_table_layout(tables)

        x = [
            [model.new_bool_var(f"x_{g}_{t}") for t in range(num_tables)]
            for g in range(num_guests)
        ]
        unseated_vars = [model.new_bool_var(f"u_{g}") for g in range(num_guests)]

        # 1. Each guest is seated at exactly one table or marked unseated
        for g in range(num_guests):
            model.add(sum(x[g][t] for t in range(num_tables)) + unseated_vars[g] == 1)
            if require_all_seated:
                model.add(unseated_vars[g] == 0)

        # A seated child must share a table with at least one eligible woman
        # from the same family. One adult can accompany multiple children.
        for child, mothers in child_mothers.items():
            for t in range(num_tables):
                model.add(x[child][t] <= sum(x[m][t] for m in mothers))

        # 2. Table seat capacity
        for t in range(num_tables):
            model.add(sum(x[g][t] for g in range(num_guests)) <= tables[t].seats)

        objective_terms: list[cp_model.LinearExpr] = []

        # 3. Hard keep_apart constraints and soft feud distance preferences.
        hard_pairs: set[tuple[int, int]] = set()
        soft_feuds: set[tuple[int, int]] = set()
        for c in problem.get("constraints") or []:
            if c.get("type") in {"keep_apart", "feud"}:
                pair = c.get("memberIds") or []
                if len(pair) == 2:
                    a_id, b_id = str(pair[0]), str(pair[1])
                    if a_id in member_idx_by_id and b_id in member_idx_by_id:
                        ga = member_idx_by_id[a_id]
                        gb = member_idx_by_id[b_id]
                        if ga != gb:
                            target = hard_pairs if c.get("type") == "keep_apart" else soft_feuds
                            target.add((min(ga, gb), max(ga, gb)))

        guest_coord_cache: dict[int, tuple[cp_model.LinearExpr, cp_model.LinearExpr]] = {}

        def _guest_coords(g_idx: int) -> tuple[cp_model.LinearExpr, cp_model.LinearExpr]:
            if g_idx not in guest_coord_cache:
                gx = sum(coords[t][0] * x[g_idx][t] for t in range(num_tables))
                gy = sum(coords[t][1] * x[g_idx][t] for t in range(num_tables))
                guest_coord_cache[g_idx] = (gx, gy)
            return guest_coord_cache[g_idx]

        for p_idx, (ga, gb) in enumerate(sorted(hard_pairs | soft_feuds)):
            for t in range(num_tables):
                if (ga, gb) in hard_pairs:
                    model.add(x[ga][t] + x[gb][t] <= 1)
                else:
                    shared = model.new_bool_var(f"feud_shared_{p_idx}_{t}")
                    model.add(x[ga][t] + x[gb][t] - 1 <= shared)
                    objective_terms.append(2 * _W_FEUD_NEIGHBOR * shared)

            if num_tables >= 2:
                for t1 in range(num_tables):
                    if neighbors[t1]:
                        adj_pen = model.new_bool_var(f"disp_adj_{p_idx}_{t1}")
                        model.add(
                            x[ga][t1] + sum(x[gb][t2] for t2 in neighbors[t1]) - 1 <= adj_pen
                        )
                        objective_terms.append(_W_FEUD_NEIGHBOR * adj_pen)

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
                    objective_terms.append(_W_FEUD_DIST * shortfall)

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
                for other in sorted({t} | neighbors[t]):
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

        # 5. Prefer accessible seats for wheelchair users and warm seats for seniors.
        for g, guest in enumerate(guests):
            objective_terms.append(_W_UNSEATED * unseated_vars[g])
            if not guest.uncertain:
                objective_terms.append(10_000 * unseated_vars[g])
            if guest.wheelchair or guest.is_senior or guest.gender == "female":
                objective_terms.append(20_000 * unseated_vars[g])
            for t, table in enumerate(tables):
                if not _table_eligible(guest, table):
                    model.add(x[g][t] == 0)
                warmth_cost = _warmth_cost(guest, table) + _access_cost(guest, table)
                if warmth_cost:
                    objective_terms.append(warmth_cost * x[g][t])
                if guest.uncertain:
                    waste = int("accessible" in table.tags and not guest.wheelchair)
                    waste += int("warm" in table.tags and not guest.is_senior)
                    if waste:
                        objective_terms.append(3 * waste * x[g][t])

        # Prefer using fewer tables and avoid leaving one empty seat when possible.
        for t, table in enumerate(tables):
            load = sum(x[g][t] for g in range(num_guests))
            used = model.new_bool_var(f"table_used_{t}")
            model.add(load >= 1).only_enforce_if(used)
            model.add(load == 0).only_enforce_if(used.Not())
            objective_terms.append(_W_TABLE_USED * used)
            if table.seats > 1:
                one_empty = model.new_bool_var(f"one_empty_{t}")
                model.add(load == table.seats - 1).only_enforce_if(one_empty)
                model.add(load != table.seats - 1).only_enforce_if(one_empty.Not())
                objective_terms.append(_W_ONE_EMPTY_SEAT * one_empty)

        # 6. Prefer whole families at one table. Split them when capacity requires it.
        preferred_groups: list[list[int]] = []
        near_pairs: set[tuple[int, int]] = set()
        for f_idx, fam_members in enumerate(family_member_indices):
            if len(fam_members) <= 1:
                continue
            member_set = set(fam_members)
            has_conflict = any(a in member_set and b in member_set for a, b in hard_pairs)
            has_conflict |= any(guests[g].is_womenizer for g in fam_members) and any(
                guests[g].gender in {"female", None} and not guests[g].is_womenizer
                for g in fam_members
            )
            if not has_conflict and any(
                table.seats >= len(fam_members) and all(
                    _table_eligible(guests[g], table)
                    for g in fam_members
                ) for table in tables
            ):
                preferred_groups.append(fam_members)

            for t in range(num_tables):
                used = model.new_bool_var(f"family_{f_idx}_{t}")
                model.add_max_equality(used, [x[g][t] for g in fam_members])
                objective_terms.append(_W_FAMILY_SPLIT * used)
                singleton = model.new_bool_var(f"family_singleton_{f_idx}_{t}")
                count = sum(x[g][t] for g in fam_members)
                model.add(count == 1).only_enforce_if(singleton)
                model.add(count != 1).only_enforce_if(singleton.Not())
                objective_terms.append(_W_FAMILY_SINGLETON * singleton)

            for senior in (g for g in fam_members if guests[g].is_senior):
                for relative in fam_members:
                    pair = (min(senior, relative), max(senior, relative))
                    if senior == relative or pair in hard_pairs or pair in near_pairs:
                        continue
                    if (guests[senior].is_womenizer and guests[relative].gender in {"female", None}) or (
                        guests[relative].is_womenizer and guests[senior].gender in {"female", None}
                    ):
                        continue
                    near_pairs.add(pair)
                    for t in range(num_tables):
                        far = [j for j in range(num_tables) if j != t and j not in neighbors[t]]
                        if far:
                            model.add(x[senior][t] + sum(x[relative][j] for j in far) <= 1)

            # Penalize both the overall spread and the distance of each seated pair.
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
            objective_terms.append(spread_weight * (3 * (max_x - min_x) + 2 * (max_y - min_y)))
            for a, b in combinations(fam_members, 2):
                ax, ay = _guest_coords(a)
                bx, by = _guest_coords(b)
                dx = model.new_int_var(0, 100, f"family_dx_{a}_{b}")
                dy = model.new_int_var(0, 100, f"family_dy_{a}_{b}")
                model.add_abs_equality(dx, ax - bx)
                model.add_abs_equality(dy, ay - by)
                distance = model.new_int_var(0, 500, f"family_distance_{a}_{b}")
                model.add(distance == 3 * dx + 2 * dy).only_enforce_if(
                    [unseated_vars[a].Not(), unseated_vars[b].Not()]
                )
                model.add(distance == 0).only_enforce_if(unseated_vars[a])
                model.add(distance == 0).only_enforce_if(unseated_vars[b])
                objective_terms.append(distance)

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
            for lang in sorted(guest.languages):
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
            shared_langs = [lang for lang in sorted(guest.languages) if lang in lang_ge2]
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

        # Only tables with identical effects on the model may be exchanged.
        # Position and adjacency matter whenever a spatial rule is active.
        spatial_rules = bool(
            hard_pairs or soft_feuds or (protected and separated)
            or any(len(group) > 1 for group in family_member_indices)
            or any(len(group) > 1 for group in by_community.values())
            or any(len(group) > 1 for group in by_language.values())
            or any(len(group) > 1 for group in cousins_by_side.values())
        )
        equivalent: dict[tuple[Any, ...], list[int]] = defaultdict(list)
        for t, table in enumerate(tables):
            location = (coords[t], frozenset(neighbors[t] | {t})) if spatial_rules else None
            equivalent[(table.seats, table.tags, location)].append(t)
        interchangeable = [group for group in equivalent.values() if len(group) > 1]
        for group in interchangeable:
            for a, b in zip(group, group[1:]):
                model.add(sum(x[g][a] for g in range(num_guests)) >=
                          sum(x[g][b] for g in range(num_guests)))

        feud_adj: dict[int, set[int]] = defaultdict(set)
        for ga, gb in hard_pairs:
            feud_adj[ga].add(gb)
            feud_adj[gb].add(ga)
        near_adj: dict[int, set[int]] = defaultdict(set)
        for ga, gb in near_pairs:
            near_adj[ga].add(gb)
            near_adj[gb].add(ga)

        greedy_tables = _build_greedy_assignment(
            guests, tables, coords, neighbors, feud_adj, near_adj, preferred_groups, child_mothers
        )
        # Canonicalize equivalent tables so the hint also satisfies load ordering.
        for group in interchangeable:
            by_load = sorted(group, key=lambda t: (-greedy_tables.count(t), t))
            remap = dict(zip(by_load, group))
            greedy_tables = [remap.get(t, t) if t is not None else None for t in greedy_tables]
        if not _valid_assignment(
            greedy_tables, guests, tables, neighbors, hard_pairs, near_pairs, child_mothers
        ):
            raise RuntimeError("Greedy seating violated a hard constraint.")
        greedy_complete = all(table is not None for table in greedy_tables)
        hint_tables = greedy_tables if not require_all_seated or greedy_complete else []
        for g, chosen_t in enumerate(hint_tables):
            model.add_hint(unseated_vars[g], int(chosen_t is None))
            for t in range(num_tables):
                model.add_hint(x[g][t], int(t == chosen_t))

        model.minimize(sum(objective_terms))

        elapsed_build_sec = time.perf_counter() - started
        remaining_budget_sec = max(1.0, time_limit_sec - elapsed_build_sec)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = remaining_budget_sec
        solver.parameters.random_seed = seed
        try:
            workers = int(os.environ.get("SOLVER_WORKERS", "1"))
        except ValueError:
            workers = 1
        solver.parameters.num_search_workers = min(8, max(1, workers))
        solve_status = solver.solve(model)

        if solve_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            chosen = [
                next((t for t in range(num_tables) if solver.value(x[g][t])), None)
                for g in range(num_guests)
            ]
            chosen_score = _assignment_score(
                chosen, guests, tables, coords, neighbors, max_manhattan,
                family_member_indices, hard_pairs | soft_feuds,
            )
            greedy_score = _assignment_score(
                greedy_tables, guests, tables, coords, neighbors, max_manhattan,
                family_member_indices, hard_pairs | soft_feuds,
            )
            use_greedy = (
                solve_status == cp_model.FEASIBLE and greedy_score < chosen_score
                and (not require_all_seated or greedy_complete)
            )
            if use_greedy:
                chosen, chosen_score = greedy_tables, greedy_score
            status_str = "optimal" if solve_status == cp_model.OPTIMAL else "feasible"
        elif solve_status == cp_model.UNKNOWN:
            if require_all_seated and not greedy_complete:
                raise SeatingSearchTimeoutError(
                    "The solver reached its time limit before finding a complete seating plan. "
                    "Review accessibility and separation rules or increase the solver time limit."
                )
            chosen = greedy_tables
            chosen_score = _assignment_score(
                chosen, guests, tables, coords, neighbors, max_manhattan,
                family_member_indices, hard_pairs | soft_feuds,
            )
            use_greedy = True
            status_str = "feasible"
        elif solve_status == cp_model.INFEASIBLE and require_all_seated:
            raise SeatingConstraintsError(
                "There are enough chairs overall, but accessibility, child pairing or separation "
                "rules prevent seating everyone. Review the family groups and table settings."
            )
        else:
            raise RuntimeError(f"CP-SAT failed to solve the seating model: {solver.status_name(solve_status)}")

        assignments = [
            PlanAssignment(memberId=guest.member_id, tableId=tables[t].table_id, tentative=guest.uncertain)
            for guest, t in zip(guests, chosen) if t is not None
        ]
        unseated = [guest.member_id for guest, t in zip(guests, chosen) if t is None]
        objective_val = float(chosen_score)

        solve_ms = max(1, int((time.perf_counter() - started) * 1000))
        notes = f"Seated {len(assignments)} guest(s) across {num_tables} table(s)."
        if access_shortage:
            notes += (
                f" Accessible tables are short by {access_shortage} seat(s). "
                "Mark physically accessible tables in Setup and regenerate."
            )
        inaccessible_assignments = sum(
            guest.wheelchair and t is not None and "accessible" not in tables[t].tags
            for guest, t in zip(guests, chosen)
        )
        if inaccessible_assignments:
            notes += (
                f" {inaccessible_assignments} wheelchair user(s) are seated at tables without "
                "the accessible tag. Review access arrangements."
            )
        if unverified_children:
            notes += (
                f" {unverified_children} child(ren) have no recorded female family member over 20. "
                "Review their family groups to confirm accompanying adults."
            )
        accessible_without_warmth = sum(
            guest.wheelchair and guest.is_senior and t is not None
            and "accessible" in tables[t].tags and "warm" not in tables[t].tags
            for guest, t in zip(guests, chosen)
        )
        if accessible_without_warmth:
            notes += (
                f" {accessible_without_warmth} senior wheelchair user(s) seated at accessible tables"
                " without the warm tag."
            )
        if use_greedy:
            notes += (
                " Used the greedy fallback after the solver reached its limit."
                if solve_status == cp_model.UNKNOWN
                else " The greedy plan scored better than the solver's current plan."
            )
        elif solve_status == cp_model.FEASIBLE:
            notes += " Solver stopped with a feasible plan before proving optimality."
        if unseated:
            notes += f" {len(unseated)} unseated."
        if unseated:
            unseated_ids = set(unseated)
            missing_children = sum(guests[g].member_id in unseated_ids for g in child_mothers)
            if missing_children:
                notes += (
                    f" {missing_children} child(ren) could not be seated with a female family member"
                    " over 20. Check family groups and table capacity."
                )
            missing_warm = sum(g.is_senior and g.member_id in unseated_ids for g in guests)
            missing_access = sum(g.wheelchair and g.member_id in unseated_ids for g in guests)
            if missing_warm or missing_access:
                notes += (
                    f" Unseated guests include {missing_warm} seniors and {missing_access} wheelchair users."
                    " Review total capacity and separation requests."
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
            unseatedReasons={
                guests[g].member_id: _unseated_reason(
                    g, chosen, guests, tables, neighbors, hard_pairs, near_pairs, child_mothers
                )
                for g, table in enumerate(chosen) if table is None
            },
            stats=PlanStats(
                status=status_str,
                objective=objective_val,
                solveMs=solve_ms,
                notes=notes,
            ),
        )
