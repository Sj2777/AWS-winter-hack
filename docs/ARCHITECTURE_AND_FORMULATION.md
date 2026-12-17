# Indian Wedding (Shaadi) Seating Optimization System — Architecture & Formulation

## 1. Complete Mathematical Formulation

We use a **Hierarchical Two-Stage Formulation** that separates **Table-Level Assignment (Stage 1)** from **Seat-Level Assignment & Polishing (Stage 2)**. This keeps the global model compact and scales cleanly to 500+ guests.

### Sets & Precomputed Structures
- $G$: Active confirmed guests ($|G| \approx 200\text{–}500$, excluding `CANCELLED`).
- $T$: Tables, each with capacity $C_t$, exclusivity $E_t$, prestige $P_t \in [0,10]$, and zone scores.
- $S_t$: Physical seats at table $t \in T$; $S = \bigcup_{t \in T} S_t$.
- $d(t_1, t_2)$: Precomputed Euclidean distance between table centers.
- $\mathcal{A}(s) \subset S_{t(s)}$: Precomputed set of seats adjacent to seat $s$ (circular wrap-around for round tables; linear + across-table for rectangular/banquet tables).
- $\text{compat}(g, s) \in \{0,1\}$: Precomputed hard compatibility (wheelchair, walker, forbidden seats).

---

### Stage 1: Table-Level Assignment
**Decision Variables:**
$$x_{g,t} \in \{0, 1\} \quad \forall g \in G, t \in T \quad (1 \text{ iff guest } g \text{ is seated at table } t)$$

**Hard Constraints:**
1. **Unique Table per Guest:**
   $$\sum_{t \in T} x_{g,t} = 1 \quad \forall g \in G$$
2. **Table Capacity:**
   $$\sum_{g \in G} x_{g,t} \le C_t^{\text{usable}} \quad \forall t \in T$$
3. **Accessible Seat Capacity (Cross-Stage Feasibility Guarantee):**
   $$\sum_{g \in G_{\text{wc}}} x_{g,t} \le |\{s \in S_t : \text{WHEELCHAIR\_ACCESSIBLE} \in \text{features}(s)\}| \quad \forall t \in T$$
4. **Locked Guests (Bride, Groom, Parents, Key Elders):**
   $$x_{g, t^*(g)} = 1 \quad \forall g \in G_{\text{locked}}$$
5. **Table Exclusivity (`BRIDE_ONLY`, `GROOM_ONLY`, `VIP_ONLY`, `ALL_LADIES`, `ALL_GENTS`):**
   $$x_{g,t} = 0 \quad \forall (g,t) \text{ violating } E_t \text{ (unless } g \text{ is explicitly locked to } t\text{)}$$
6. **Infants/Toddlers with Mother ("Mama") or Guardian:**
   $$x_{c,t} = x_{m,t} \quad \forall (c,m) \in R_{\text{guardian}}, \forall t \in T$$
7. **Do-Not-Sit-Together & Medical Separation (Feuding Uncles, Ex-Partners):**
   $$x_{a,t} + x_{b,t} \le 1 \quad \forall (a,b) \in R_{\text{DNST}}, \forall t \in T$$
   $$x_{a,t_1} + x_{b,t_2} \le 1 \quad \forall (a,b) \in R_{\text{DNST}}, \forall t_1, t_2 \text{ with } d(t_1, t_2) < d_{\min}(a,b)$$

**Soft Objectives (Maximize Weighted Sum):**
- **Couples Together ($w_{\text{spouse}}$) / Apart ($-w_{\text{apart}}$):**
  Using half-relaxed indicator $z_{a,b,t} \in \{0,1\}$:
  - When `prefer_together=True`: $z_{a,b,t} \le x_{a,t},\; z_{a,b,t} \le x_{b,t}$, maximize $\sum_t w_{\text{spouse}} z_{a,b,t}$.
  - When `prefer_together=False`: $z_{a,b,t} \ge x_{a,t} + x_{b,t} - 1$, minimize $\sum_t w_{\text{apart}} z_{a,b,t}$.
- **Cousin & Friend Clusters:** Same linearized $z_{a,b,t}$ over sparse relationship edges.
- **Language & Community Clustering in $O(T \cdot K)$ (Avoiding $O(N^2)$ Blowup):**
  For each attribute group $G_k$ (e.g., Gujarati speakers) and table $t$, introduce $p_{k,t} \in \{0,1\}$ with $p_{k,t} \ge x_{g,t}\; \forall g \in G_k$. Reward:
  $$w_k \sum_{t \in T} \left(\sum_{g \in G_k} x_{g,t} - p_{k,t}\right)$$
  A group of $m$ guests at one table earns $w_k(m-1)$ points; splitting them across $m$ tables earns $0$.
- **Alcohol vs Conservative Elders:**
  For each table $t$, indicators $h^{\text{alc}}_t \ge x_{g,t}$ ($\forall g \in G_{\text{alc}}$) and $h^{\text{cons}}_t \ge x_{g,t}$ ($\forall g \in G_{\text{cons}}$), with clash $c_t \ge h^{\text{alc}}_t + h^{\text{cons}}_t - 1$. Penalize $-w_{\text{alc\_cons}} \sum_t c_t$.
- **Hierarchy & Respect (`HIERARCHY_ABOVE(a, b)`):**
  Deficit $\delta_{a,b} \ge \sum_t P_t x_{b,t} - \sum_t P_t x_{a,t},\; \delta_{a,b} \ge 0$. Penalize $-w_{\text{hier}} \delta_{a,b}$.
- **Zone & Proximity Scores:** Linear terms $\sum_{g,t} \text{score}(g,t) x_{g,t}$ for elders (quiet, restroom), early leavers (exit), VIPs (prestige), stage, and buffet.

---

### Stage 2: Seat-Level Assignment (Per-Table Subproblems)
For each table $t$ with assigned guest set $G_t$:
**Decision Variables:** $y_{g,s} \in \{0,1\} \quad \forall g \in G_t, s \in S_t$.

**Hard Constraints:**
1. $\sum_{s \in S_t} y_{g,s} = 1 \;\forall g \in G_t$, and $\sum_{g \in G_t} y_{g,s} \le 1 \;\forall s \in S_t$.
2. $y_{g,s} = 0$ if $\text{compat}(g,s) = 0$ (wheelchair, walker, forbidden seats).
3. $y_{g,s^*(g)} = 1$ for seat-locked guests.
4. **Infant/Toddler Adjacent to Mother/Guardian:**
   $$\sum_{s' \in \mathcal{A}(s)} y_{m,s'} \ge y_{c,s} \quad \forall s \in S_t$$

**Soft Objectives:**
- Adjacent seat bonus for spouses, cousins, and friends: $z^{\text{adj}}_{a,b,s_1,s_2} \le y_{a,s_1},\; z^{\text{adj}}_{a,b,s_1,s_2} \le y_{b,s_2}$.
- Seat-level environmental penalties/bonuses (elders away from `NEAR_AC_VENT`, `NEAR_SPEAKER`, `HIGH_TRAFFIC`; early leavers on `NEAR_EXIT`).

---

## 2. System Architecture & Dynamic Re-Optimization

```
[Planner UI / JSON] ──▶ [Pydantic Data Models] ──▶ [PrecomputedGeometry]
                                                          │
      ┌───────────────────────────────────────────────────┘
      ▼
[Stage 1: Global Table CP-SAT] ──(INFEASIBLE)──▶ [Assumption-Based Conflict Extractor]
      │ (OPTIMAL / FEASIBLE)
      ▼
[Stage 2: Per-Table Seat CP-SAT] ──▶ [Formatter: Rosters + Floorplan + Diff]
```

### Handling Late RSVPs, Cancellations & +1s
1. **Cancelled Guests:** Filtered out before Stage 1; their seats are freed immediately.
2. **Warm-Start (`AddHint`):** Every returning guest is hinted to their previous table/seat so CP-SAT immediately has a high-quality incumbent.
3. **Minimal Disruption (`fixed_guest_ids` + `soft_anchor_previous`):**
   - Planners can freeze confirmed tables (`fixed_guest_ids`), forcing CP-SAT to only place late RSVPs/+1s and unfixed guests.
   - Alternatively, `soft_anchor_previous=True` adds `stability_anchor_bonus * x[g, prev_table]`, allowing the solver to move a few guests *only* if needed to accommodate a +1 next to their partner.
4. **UNSAT Diagnostics (`AddAssumptions`):** If a planner's manual lock conflicts with a hard rule (e.g., locking two feuding uncles to the same table), Stage 1 re-runs with assumption literals and returns `SufficientAssumptionsForInfeasibility()` naming the exact conflicting constraints.

---

## 3. Solver Comparison: When to Use What

| Solver / Paradigm | Strengths | Best Used When |
|---|---|---|
| **Google OR-Tools CP-SAT** *(Primary)* | Native boolean/logical constraints, fast `AddHint` warm-starts, `AddAssumptions` UNSAT core, free & Apache-2.0. | 200–600 guests, rich cultural/logical rules, batch + fast incremental re-opt (1–10s). |
| **Timefold (OptaPlanner)** | Incremental score calculation, continuous shadow-variable local search, real-time drag-and-drop UI. | Sub-second interactive "live canvas" editing where planners drag guests and want instant score deltas. |
| **Gurobi / HiGHS (MILP)** | Strong LP relaxation for pure linear network/assignment flows. | Massive 1,500+ guest conventions with mostly linear objectives and few logical implications. |
| **Hybrid (CP-SAT + Local Search)** | CP-SAT guarantees hard-constraint feasibility; 2-opt/swap local search polishes soft scores. | Ultra-dense 500+ guest venues near 98% capacity where global CP-SAT optimality proof is slow. |

---

## 4. Scaling to 400–500+ Guests
1. **Hierarchical Decomposition:** Reduces $450 \times 450 = 202,500$ seat variables to $450 \times 45 = 20,250$ table variables in Stage 1, followed by 45 tiny $10 \times 10$ Stage 2 problems (<1 ms each).
2. **Linear Attribute Grouping:** Language/community clustering uses $O(T \cdot K)$ presence indicators instead of $O(N^2 \cdot T)$ pairwise variables.
3. **Half-Relaxation of Pairwise Indicators:** Only upper bounds (`z <= xa, z <= xb`) for positive rewards; only lower bounds (`z >= xa + xb - 1`) for penalties.
4. **Portfolio Parallelism:** `num_search_workers = 8` with a 10s time cap returns near-optimal feasible solutions reliably.
