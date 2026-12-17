# Shaadi Seating Optimization — Complete Workflow Architecture, Working & Use Cases

## 1. End-to-End Workflow Architecture

```mermaid
flowchart TD
    A["Planner Inputs: Guests, Relationships, Venue Layout, Weights"] --> B["Filter Active Guests (Drop CANCELLED RSVPs)"]
    B --> C["PrecomputedGeometry: Table Distances, Seat Adjacency, Zone Scores"]
    C --> D["Stage 1: Global Table-Level CP-SAT"]
    D -->|"OPTIMAL / FEASIBLE"| E["Stage 2: Per-Table Seat-Level CP-SAT"]
    D -->|"INFEASIBLE (Conflicting Rules)"| F["UNSAT Diagnostics (AddAssumptions)"]
    F --> G["Report Exact Conflicting Constraints to Planner"]
    E --> H["Outputs: Web Floorplan, Table Rosters, 3 Excel Reports"]
    H --> I{"Late RSVP, +1, or Cancellation?"}
    I -->|"Yes"| J["Warm-Start (AddHint) + Freeze 90% (fixed_guest_ids)"]
    J --> D
    I -->|"No"| K["Final Print & Seating Cards"]
```

### How It Works Step-by-Step
1. **Data Ingestion (`models.py`):**
   - **Guests** carry side (`bride`, `groom`, `mutual`, `vip`), `age_group` (`infant_toddler` to `senior_elder`), `mobility` (`wheelchair`, `walker`, `limited_mobility`, `pregnant`), `languages`, `community`, `alcohol_consumer`, `conservative_elder`, `must_leave_early`, `rsvp_status`, and optional `locked_table_id` / `locked_seat_id` / `guardian_id`.
   - **Relationships** define `spouse` (`prefer_together` True or False), `cousin_group`, `friend_group`, `do_not_sit_together` (`min_table_distance`), `medical_separation`, and `hierarchy_above`.
   - **VenueLayout** defines tables (shape, capacity, exclusivity, coordinates) and landmarks (stage, buffet, exits, restrooms, speakers, AC vents).
2. **Geometry Pre-computation (`geometry.py`):**
   - Computes inter-table Euclidean distances $d(t_1, t_2)$, intra-table adjacent seat sets $\mathcal{A}(s)$ (circular wrap-around for round tables, linear + across-table for rectangular tables), and seat compatibility (wheelchair/walker/forbidden).
3. **Stage 1 — Global Table Assignment (`solver.py`):**
   - Assigns every active guest to one table in seconds using Google OR-Tools CP-SAT.
   - Guarantees all table-level **hard constraints** (capacity, accessible seat counts, locks, exclusivity, toddlers with guardians, feuding separations).
   - Optimizes weighted **soft preferences** (couples together or apart, cousin/friend clusters, language/community grouping, elder quiet/restroom zones, alcohol vs. conservative separation, VIP prestige).
4. **Stage 2 — Per-Table Seat Assignment (`solver.py`):**
   - Runs a tiny, sub-millisecond CP-SAT solve for each table independently.
   - Enforces **seat-level hard rules** (exact seat locks, wheelchair/walker seats, toddler **adjacent** to mother/guardian).
   - Polishes **seat-level soft preferences** (spouses/friends in adjacent seats, elders away from AC vents and speakers, early leavers on exit-facing seats).
5. **Outputs & Exports (`formatter.py`, `export_excel.py`, `web.py`):**
   - Interactive 2D floorplan & guest search at `http://localhost:8088`.
   - Three Excel reports: `1_all_guests_invited.xlsx`, `2_guests_attending.xlsx`, and `3_guest_relationships.xlsx` (table-wise).

---

## 2. Real-World Shaadi Use Cases & Worked Examples

### Use Case 1: Feuding Uncles (Hard Separation + Distance)
- **Scenario:** `Chacha Harish` (Groom side) and `Mama Suresh` (Bride side) have a long-standing property dispute and cannot even be at neighboring tables.
- **Model:**
  ```python
  Relationship(
      guest_a="G_UNCLE_A",
      guest_b="G_UNCLE_B",
      rel_type=RelationshipType.DO_NOT_SIT_TOGETHER,
      min_table_distance=10.0,
      notes="Long-standing property dispute",
  )
  ```
- **Result:** `DoNotSitTogetherTableRule` blocks them from sharing any table *and* blocks any pair of tables closer than `10.0m`. In the 250-guest run, Chacha Harish is placed at `T18` and Mama Suresh at `T30` (far apart).

---

### Use Case 2: Small Child / Toddler Always with Mother ("Mama")
- **Scenario:** 2-year-old `Aarav (Toddler)` must sit at the same table as his mother `Priya (Cousin Mom)`, and must be right next to her so she can feed/manage him.
- **Model:**
  ```python
  Guest(
      id="G_TODDLER_1",
      name="Aarav (Toddler)",
      age_group=AgeGroup.INFANT_TODDLER,
      guardian_id="G_MAMA_1",
  )
  ```
- **Result:**
  - **Stage 1 (`InfantWithGuardianTableRule`):** Forces `x[Aarav, t] == x[Priya, t]` for all tables `t`.
  - **Stage 2 (`InfantAdjacentToGuardianSeatRule`):** Forces `Priya` onto a seat in `adjacent_seats[Aarav's seat]`. In the solved plan, Aarav is at `T13_S6` and Priya is right next to him at `T13_S7`.

---

### Use Case 3: Most Couples Sit Apart, Some Sit Together
- **Scenario:** In traditional Indian weddings, many couples sit separately (wives with ladies/natal family, husbands with gents/friends), while younger/modern couples want to sit together.
- **Model:**
  - Couple wanting to sit apart: `Relationship(guest_a=h, guest_b=w, rel_type=RelationshipType.SPOUSE, prefer_together=False)` (and optionally `prefer_all_ladies=True`).
  - Couple wanting to sit together: `Relationship(guest_a=h, guest_b=w, rel_type=RelationshipType.SPOUSE, prefer_together=True)`.
- **Result:** `RelationshipClusterTableRule` penalizes (`-80`) same-table placement when `prefer_together=False` and rewards (`+120`) same-table + adjacent-seat placement when `prefer_together=True`.

---

### Use Case 4: Wheelchair Elders & Alcohol vs. Conservative Guests
- **Scenario:** `Dadi Savitri` uses a wheelchair and is conservative; young friends at the wedding consume alcohol.
- **Result:**
  1. `TableAccessibleCapacityRule` + `AccessibilityAndForbiddenSeatRule` ensure `Dadi Savitri` is placed in a `WHEELCHAIR_ACCESSIBLE` seat (`S1`) at a quiet table near restrooms.
  2. `AlcoholVsConservativeRule` penalizes (`-90`) any table that has both an `alcohol_consumer` and a `conservative_elder`, cleanly separating party tables from elder tables.

---

### Use Case 5: Wedding-Eve Late RSVP (+1) & Cancellation
- **Scenario:** At 10 PM before the Sangeet/Shaadi, 1 guest cancels and `Late Uncle Vikram` confirms with a `+1` (`Aunty Priya`). The planner has already printed 90% of table cards.
- **Workflow (`solver.solve`):**
  ```python
  reopt_sol = solver.solve(
      guests,
      rels,
      venue,
      previous_solution=initial_sol,
      fixed_guest_ids=fixed_90_percent_ids,  # Hard-locked to previous tables
      soft_anchor_previous=True,             # Soft bonus to keep remaining 10% stable
  )
  ```
- **Result:** The cancelled guest's seat is freed, `fixed_guest_ids` have **0 moved guests**, and the new couple is slotted into open seats (together) in ~1–3 seconds.

---

### Use Case 6: Impossible Manual Edit (UNSAT Conflict Diagnostics)
- **Scenario:** A planner accidentally locks both `Uncle 1` and `Uncle 2` (who have a `DO_NOT_SIT_TOGETHER` rule) to `Table T1`.
- **Result:** Stage 1 detects `INFEASIBLE`, automatically re-runs with `AddAssumptions`, and returns the exact conflicting constraint labels (`lock_table_U1`, `lock_table_U2`, `dnst_U1_U2_T1`) so the planner knows immediately *why* it failed and which lock to undo.

---

## 3. Planner Operational Timeline

| Timeline | Action in System |
|---|---|
| **T-30 Days** | Import initial guest list & venue floorplan; lock Bride, Groom, Parents to `T_HEAD`. |
| **T-7 Days** | Enter feuding pairs, toddlers, wheelchair needs, and language/cousin groups; run first full solve & tune `OptimizationWeights`. |
| **T-1 Day** | Process cancellations & late `+1`s using **Warm-Start Re-Opt (90% Frozen)** so printed place cards remain valid. |
| **Wedding Day** | Export `2_guests_attending.xlsx` (ushers' check-in sheet) and `3_guest_relationships.xlsx` (table-wise planner reference). |
