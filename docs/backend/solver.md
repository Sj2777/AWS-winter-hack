# Cluster Seating Solver (`backend/app/plans/cluster_solver.py`)

Current as of **RS-11a** on branch `redesign/solver`.

## Pipeline
1. `build_problem_input(...)` (`backend/app/domain/services/problem_builder.py`) converts event, guests, and clusters into a pure `ProblemInput` dict (`redesign_plan.md` §7.2) with no private guest fields.
2. `cluster_solver.solve_problem(problem, *, seed=1, time_limit_sec=None, workers=None)` runs:
   - Deterministic pin resolution (`_resolve_pins`)
   - Deterministic greedy placement (`greedy_place`) — used as both the CP-SAT warm-start hint and fallback
   - OR-Tools CP-SAT optimization over whole clusters (`x[c][t]`) and oversized splittable clusters (`nN[c][t]`, `nL[c][t]`, `z[c][t]`, `anchor[c][t]`)
   - Objective comparison using one shared evaluator (`_score_solution`); returns greedy if CP-SAT returns `UNKNOWN`/`MODEL_INVALID`/`INFEASIBLE` or scores worse
3. Output is a plain dict matching `contracts/examples/plan-output.json` (`assignments` with `memberId`, `unseated`, `unseatedReasons`, `stats` with `clusterSplits`, `solver`, `solveTimeSec`, `notes`).

## Hard & Soft Rules

### Hard rules
- Each whole cluster is seated atomically (`sum_t x[c][t] + u[c] == 1`).
- Physical capacity: `pinned + free_occ <= table.seats`.
- Buffer policy: non-pinned normal guests at table `t` ≤ `table.seats - buffer_share[t]`. Low-priority guests and pinned guests are exempt from the buffer cap (still consume physical seats).
- `keep_apart`: clusters containing opposing guests cannot share a table (including split clusters via `z[c][t]` and pinned clusters). Intra-cluster `keep_apart` does not crash; it leaves the cluster seated and emits `keep_apart_inside_cluster`.
- Hard pins: `pinnedAssignments` and `cluster.pinnedTableId` are resolved before CP-SAT and greedy run.

### Final Weights Table (`cluster_solver.py`)
| Constant | Value | Meaning |
|---|---:|---|
| `_MAX_GUESTS` | `1_000` | Max supported guests per event |
| `_W_UNSEATED_NORMAL` | `1_000_000` | Per unseated `normal`-priority guest |
| `_W_UNSEATED_LOW` | `500` | Per unseated `low`-priority guest |
| `_W_ACCESS_MISSING` | `100_000` | Per wheelchair cluster placed on non-`accessible` table |
| `_W_SENIOR_COLD` | `50_000` | Per elders/senior cluster placed on non-`warm` table |
| `_W_KIDS_NO_TAG` | `10_000` | Per kids cluster placed on non-`kids` table |
| `_W_SPLIT_PART` | `20_000` | Per extra table used by an oversized split cluster |
| `_W_SPLIT_FAR` | `300_000` | Per non-adjacent part when a star around the anchor is impossible |
| `_W_FEUD_SAME_TABLE` | `5_000` | Per `feud` cluster pair sharing a table |
| `_W_TABLE_USED` | `8` | Per occupied table (compactness) |
| `_W_ONE_EMPTY_SEAT` | `3` | Per occupied table left with exactly 1 empty seat |

Dominance guard (asserted at import time): `_W_UNSEATED_NORMAL > _MAX_GUESTS * _W_UNSEATED_LOW` (`1_000_000 > 500_000`), so one normal guest strictly outweighs all low-priority guests combined.

## Buffer & Neighbour Rules
- **Buffer (`backend/app/plans/buffer.py`):** `base = buffer_seats // n`, `rem = buffer_seats % n`; the first `rem` tables in **problem order** receive `base + 1`, the rest `base`. Example: `10` buffer seats across `25` tables → `t1..t10` reserve `1` seat each, `t11..t25` reserve `0`. Acceptable for MVP; revisit if spatial buffer spread is needed.
- **Neighbours (`backend/app/plans/layout.py`):** prefers explicit `neighbors` list if provided; otherwise uses a scale-independent rule with `d(a, b) = hypot((xa - xb) * 1.5, ya - yb)` (3:2 hall aspect), `m = median(positive nearest-neighbour distances)`, `thr = 1.5 * m + 1e-9`, plus guaranteed nearest-neighbour edge per table (symmetric).

## Oversized Clusters & Pins
- A cluster is **oversized** iff no single table satisfies `size <= seats` AND `normalCount <= seats - bufferShare`.
- Only oversized clusters are splittable (star around an `anchor` table with soft far-part penalty `_W_SPLIT_FAR`).
- Member-to-part assignment is deterministic post-processing (within normal/low buckets: wheelchair → `accessible`, seniors → `warm`, kids → `kids`, rest by id).
- If a whole-cluster pin cannot fit, all its members stay unseated with `pin_exceeds_capacity`.
- If members of one cluster are pinned to different tables (`pins_span_tables`), each valid pin is honoured per guest, unpinned members fill pinned tables (else `no_seat_at_pinned_table`), and the cluster id appears in `stats.clusterSplits`.

## Chosen Parameters (RS-11a Calibration)
| Parameter | Value | Reason |
|---|---|---|
| `_DEFAULT_MAX_DET_TIME` | `15.0` | **Primary** stopping rule — machine-speed independent |
| `_DEFAULT_RELATIVE_GAP_LIMIT` | `0.005` (0.5%) | Cuts `250` solve time from ~9.3s → ~5.0s with exact optimum `20200` (worst-case cost on `20200` is ~101 pts) |
| `_DEFAULT_TIME_LIMIT_SEC` | `15.0` (max `20.0`) | **Safety** wall cap (`SOLVER_TIME_LIMIT_SEC` override) |
| Default `num_workers` | `1` | Deterministic; Lambda 1024 MB has < 2 vCPUs (`SOLVER_WORKERS` override) |

## `stats.notes` & Reason Codes
- `stopped_by_time_cap` — wall safety cap terminated search before proving optimality/det limit
- `cluster_larger_than_table:<cid>` — oversized cluster could not fit even when split
- `pin_exceeds_capacity` — pinned cluster/guest could not fit at its target table
- `pin_unknown_id` — pin referenced missing guest or table id
- `pins_span_tables` — members of one cluster pinned to multiple tables
- `no_seat_at_pinned_table:<cid>` — unpinned member of a split-pinned cluster had no remaining seat
- `keep_apart_inside_cluster` — `keep_apart` pair belongs to the same cluster
- `split_not_adjacent:<cid>` — split cluster required a non-adjacent table
- `split_wheelchair_not_accessible:<cid>` — wheelchair member in split cluster missed an `accessible` table
- `no_buffer_seat:<cid>` / `unseated_cluster:<cid>` — unseated reason codes

## Known Limits & Deferred RS-11 Follow-ups
- VIP `front` table preference and `wantsToSitWith` soft hints for low-priority guests are not implemented.
- Symmetry-breaking constraints (ordering interchangeable tables by load) were not added in RS-11a; expected to further shrink proving time on identical-table layouts.
