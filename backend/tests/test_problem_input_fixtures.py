"""Validation tests for redesign ProblemInput fixtures and example Plan output.

NOTE: Member 1's Step 0 cluster-based ProblemInput Pydantic stubs do not exist in
``app.domain.models`` yet (the existing ``ProblemInput`` still uses ``families[]``).
This test defines a temporary mirror model matching ``redesign_plan.md`` §7.2.
Replace it with the real ``ProblemInput`` import once Step 0 stubs merge.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "examples"


# --- Temporary mirror of redesign_plan.md §7.2 ProblemInput ------------------


class _Position(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: float
    y: float


class _ProblemSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seniorAge: int = Field(ge=0)
    bufferSeats: int = Field(ge=0)


class _ProblemParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timeLimitSec: int = Field(gt=0)
    seed: int


class _ProblemTable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    seats: int = Field(ge=1)
    tags: list[str]
    position: _Position


class _ProblemGuest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    age: int = Field(ge=0, le=120)
    priority: Literal["normal", "low"]
    familySide: Literal["bride", "groom"] | None
    vipTier: int = Field(ge=0, le=5)
    wheelchair: bool


class _ClusterNeeds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wheelchair: bool
    elders: bool
    kids: bool


class _ProblemCluster(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    memberIds: list[str] = Field(min_length=1)
    needs: _ClusterNeeds
    pinnedTableId: str | None
    closed: bool


class _ProblemConstraint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    type: Literal["keep_apart", "feud"]
    memberIds: list[str] = Field(min_length=2, max_length=2)


class _PinnedAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    guestId: str = Field(min_length=1)
    tableId: str = Field(min_length=1)


class _RedesignProblemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eventId: str = Field(min_length=1)
    revision: int = Field(ge=0)
    version: Literal[1]
    settings: _ProblemSettings
    params: _ProblemParams
    tables: list[_ProblemTable] = Field(min_length=1)
    guests: list[_ProblemGuest] = Field(min_length=1)
    clusters: list[_ProblemCluster] = Field(min_length=1)
    constraints: list[_ProblemConstraint]
    pinnedAssignments: list[_PinnedAssignment]


# --- Mirror of Plan output shape (redesign_plan.md §7.3) ---------------------


class _PlanAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    memberId: str
    tableId: str
    tentative: bool


class _PlanStats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["optimal", "feasible", "infeasible", "timeout"]
    objective: float
    solveMs: int = Field(ge=0)
    notes: str
    clusterSplits: list[str]


class _RedesignPlanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    eventId: str
    version: int = Field(ge=1)
    basedOnRevision: int = Field(ge=0)
    stale: bool
    assignments: list[_PlanAssignment]
    unseated: list[str]
    unseatedReasons: dict[str, str]
    stats: _PlanStats


def _buffer_shares(tables: list[_ProblemTable], total_buffer: int) -> dict[str, int]:
    """Spread bufferSeats evenly across tables (largest remainder / index tie-break)."""
    n = len(tables)
    base, rem = divmod(total_buffer, n)
    return {t.id: base + (1 if idx < rem else 0) for idx, t in enumerate(tables)}


def _load(name: str) -> dict:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "filename",
    ["problem-input-small.json", "problem-input-250.json"],
)
def test_problem_input_fixture_valid(filename: str) -> None:
    data = _load(filename)
    prob = _RedesignProblemInput.model_validate(data)

    guest_ids = [g.id for g in prob.guests]
    assert len(guest_ids) == len(set(guest_ids)), "duplicate guest ids"
    guest_by_id = {g.id: g for g in prob.guests}

    table_ids = [t.id for t in prob.tables]
    assert len(table_ids) == len(set(table_ids)), "duplicate table ids"

    # Unique cluster ids and every guest in exactly one cluster
    cluster_ids = [c.id for c in prob.clusters]
    assert len(cluster_ids) == len(set(cluster_ids)), "duplicate cluster ids"

    membership_counts: Counter[str] = Counter()
    guest_to_cluster: dict[str, str] = {}
    for c in prob.clusters:
        for mid in c.memberIds:
            assert mid in guest_by_id, f"cluster {c.id} references unknown guest {mid}"
            membership_counts[mid] += 1
            guest_to_cluster[mid] = c.id
        if c.pinnedTableId is not None:
            assert c.pinnedTableId in table_ids
        if any(guest_by_id[mid].wheelchair for mid in c.memberIds):
            assert c.needs.wheelchair is True, f"cluster {c.id} missing effective wheelchair need"

    for gid in guest_ids:
        assert membership_counts[gid] == 1, f"guest {gid} appears in {membership_counts[gid]} clusters"

    # Capacity covers all guests
    total_seats = sum(t.seats for t in prob.tables)
    assert total_seats >= len(prob.guests)

    # Constraints reference real guests; keep_apart not inside one cluster
    for con in prob.constraints:
        a, b = con.memberIds
        assert a in guest_by_id and b in guest_by_id
        assert a != b
        if con.type == "keep_apart":
            assert guest_to_cluster[a] != guest_to_cluster[b], (
                f"keep_apart {con.id} members are in same cluster"
            )

    # Accessible table exists whenever any wheelchair need exists
    needs_wheelchair = any(g.wheelchair for g in prob.guests) or any(
        c.needs.wheelchair for c in prob.clusters
    )
    if needs_wheelchair:
        assert any("accessible" in t.tags for t in prob.tables)


def test_problem_input_250_requirements() -> None:
    prob = _RedesignProblemInput.model_validate(_load("problem-input-250.json"))
    assert len(prob.guests) == 250
    assert len(prob.tables) == 25
    assert all(t.seats == 10 for t in prob.tables)
    assert prob.settings.bufferSeats == 10
    assert prob.params.timeLimitSec == 15
    assert prob.params.seed == 1
    assert prob.pinnedAssignments == []

    normal_count = sum(1 for g in prob.guests if g.priority == "normal")
    low_count = sum(1 for g in prob.guests if g.priority == "low")
    assert normal_count == 240
    assert low_count == 10

    accessible_tables = [t for t in prob.tables if "accessible" in t.tags]
    assert 1 <= len(accessible_tables) <= 2

    multi_clusters = [c for c in prob.clusters if len(c.memberIds) > 1]
    assert len(multi_clusters) == 40
    oversized = [c for c in prob.clusters if len(c.memberIds) > max(t.seats for t in prob.tables)]
    assert len(oversized) == 1
    assert len(oversized[0].memberIds) == 12
    assert any(c.needs.wheelchair for c in prob.clusters)


def test_plan_output_matches_small_fixture_and_hard_rules() -> None:
    prob = _RedesignProblemInput.model_validate(_load("problem-input-small.json"))
    plan = _RedesignPlanOutput.model_validate(_load("plan-output.json"))

    assert plan.eventId == prob.eventId
    assert plan.basedOnRevision == prob.revision
    assert plan.stats.clusterSplits == []

    guest_by_id = {g.id: g for g in prob.guests}
    table_by_id = {t.id: t for t in prob.tables}
    buf_shares = _buffer_shares(prob.tables, prob.settings.bufferSeats)

    assigned: dict[str, str] = {}
    table_total: Counter[str] = Counter()
    table_normal: Counter[str] = Counter()
    for a in plan.assignments:
        assert a.memberId in guest_by_id
        assert a.tableId in table_by_id
        assert a.memberId not in assigned
        assigned[a.memberId] = a.tableId
        table_total[a.tableId] += 1
        if guest_by_id[a.memberId].priority == "normal":
            table_normal[a.tableId] += 1

    # All guests accounted for (seated or unseated)
    assert set(assigned) | set(plan.unseated) == set(guest_by_id)
    assert not (set(assigned) & set(plan.unseated))

    # Capacity and buffer rules
    for tid, table in table_by_id.items():
        assert table_total[tid] <= table.seats
        assert table_normal[tid] <= table.seats - buf_shares[tid]

    # keep_apart respected
    for con in prob.constraints:
        if con.type == "keep_apart":
            a, b = con.memberIds
            if a in assigned and b in assigned:
                assert assigned[a] != assigned[b]

    # Clusters sit together & wheelchair cluster on accessible table
    for c in prob.clusters:
        tables_used = {assigned[mid] for mid in c.memberIds if mid in assigned}
        assert len(tables_used) <= 1, f"cluster {c.id} split across {tables_used}"
        if c.needs.wheelchair and tables_used:
            tid = next(iter(tables_used))
            assert "accessible" in table_by_id[tid].tags
