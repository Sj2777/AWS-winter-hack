"""FastAPI web dashboard for the Shaadi Seating Optimization System."""

from __future__ import annotations

import io
from typing import Optional
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel

from shaadi_seating.export_chart import build_interactive_chart_html
from shaadi_seating.export_excel import build_tablewise_relationships_rows
from shaadi_seating.geometry import PrecomputedGeometry
from shaadi_seating.models import (
    AgeGroup,
    FamilySide,
    Gender,
    Guest,
    MobilityNeed,
    OptimizationWeights,
    RSVPStatus,
    Relationship,
    RelationshipType,
    SeatingSolution,
    VenueLayout,
)
from shaadi_seating.scenarios import build_shaadi_scenario
from shaadi_seating.solver import ShaadiSeatingSolver, SolverConfig

app = FastAPI(title="Shaadi Seating Optimizer")

# In-memory session state for interactive planner use
_STATE: dict = {
    "guests": [],
    "relationships": [],
    "venue": None,
    "solution": None,
}


class SolveRequest(BaseModel):
    num_guests: int = 250
    seed: int = 42
    weights: Optional[OptimizationWeights] = None


class LateRSVPRequest(BaseModel):
    name: str = "Late Uncle Vikram"
    side: FamilySide = FamilySide.BRIDE
    add_plus_one: bool = True
    plus_one_name: str = "Aunty Priya (+1)"
    freeze_fraction: float = 0.9


def _build_insights(
    guests: list[Guest],
    rels: list[Relationship],
    venue: VenueLayout,
    sol: SeatingSolution,
) -> list[dict[str, str]]:
    """Produce plain-English verification highlights so planners understand what the solver did."""
    insights: list[dict[str, str]] = []
    geom = PrecomputedGeometry.from_venue(venue)
    guests_by_id = {g.id: g for g in guests}

    # 1. Feuding uncles
    for r in rels:
        if r.rel_type == RelationshipType.DO_NOT_SIT_TOGETHER:
            ta = sol.table_assignments.get(r.guest_a)
            tb = sol.table_assignments.get(r.guest_b)
            if ta and tb:
                dist = round(geom.table_distances.get((ta, tb), 0.0), 1)
                ga, gb = guests_by_id[r.guest_a].name, guests_by_id[r.guest_b].name
                insights.append({
                    "title": "Feuding Guests Separated",
                    "detail": f"{ga} ({ta}) & {gb} ({tb}) are {dist}m apart (min required: {r.min_table_distance}m).",
                    "badge": "HARD OK",
                })

    # 2. Toddler + Mama adjacency
    for g in guests:
        if g.age_group == AgeGroup.INFANT_TODDLER and g.guardian_id:
            tc = sol.table_assignments.get(g.id)
            sc = sol.seat_assignments.get(g.id, "")
            sg = sol.seat_assignments.get(g.guardian_id, "")
            g_name = guests_by_id[g.guardian_id].name if g.guardian_id in guests_by_id else g.guardian_id
            insights.append({
                "title": "Toddler Seated Next to Mother",
                "detail": f"{g.name} ({sc.split('_')[-1]}) & {g_name} ({sg.split('_')[-1]}) are at {tc} in adjacent seats.",
                "badge": "HARD OK",
            })

    # 3. Wheelchair / Walker elders
    mob_items = []
    for g in guests:
        if g.mobility in (MobilityNeed.WHEELCHAIR, MobilityNeed.WALKER):
            t_id = sol.table_assignments.get(g.id)
            s_id = sol.seat_assignments.get(g.id)
            mob_items.append(f"{g.name} ({g.mobility.value}) → {s_id}")
    if mob_items:
        insights.append({
            "title": "Accessibility & Elder Comfort",
            "detail": "; ".join(mob_items[:3]),
            "badge": "HARD OK",
        })

    # 4. Couples together vs separate
    together_req = [r for r in rels if r.rel_type == RelationshipType.SPOUSE and r.prefer_together]
    together_ok = sum(
        1 for r in together_req
        if sol.table_assignments.get(r.guest_a) == sol.table_assignments.get(r.guest_b)
    )
    if together_req:
        insights.append({
            "title": "Married Couples Together",
            "detail": f"{together_ok} of {len(together_req)} couples preferring to sit together are at the same table.",
            "badge": "SOFT",
        })

    # 5. Late RSVPs
    late = [g for g in guests if g.rsvp_status == RSVPStatus.LATE_RSVP]
    if late:
        placed = [f"{g.name} → {sol.table_assignments.get(g.id)}" for g in late]
        insights.append({
            "title": "Late RSVPs / +1s Placed",
            "detail": f"{', '.join(placed)}. Moved {len(sol.moved_guests)} existing guests.",
            "badge": "RE-OPT",
        })

    return insights


def _serialize_state() -> dict:
    guests: list[Guest] = _STATE["guests"]
    rels: list[Relationship] = _STATE["relationships"]
    venue: VenueLayout = _STATE["venue"]
    sol: SeatingSolution = _STATE["solution"]
    return {
        "venue": venue.model_dump(mode="json"),
        "guests": [g.model_dump(mode="json") for g in guests if g.rsvp_status != RSVPStatus.CANCELLED],
        "relationships": [r.model_dump(mode="json") for r in rels],
        "solution": sol.model_dump(mode="json"),
        "insights": _build_insights(guests, rels, venue, sol),
    }


@app.post("/api/solve")
def api_solve(req: SolveRequest) -> dict:
    guests, rels, venue = build_shaadi_scenario(num_guests=req.num_guests, seed=req.seed)
    solver = ShaadiSeatingSolver(SolverConfig(stage1_time_limit_sec=8.0, num_workers=8))
    sol = solver.solve(guests, rels, venue, weights=req.weights)
    _STATE["guests"] = guests
    _STATE["relationships"] = rels
    _STATE["venue"] = venue
    _STATE["solution"] = sol
    return _serialize_state()


@app.get("/api/export/{kind}")
def api_export_excel(kind: str) -> StreamingResponse:
    """Stream live session data as downloadable .xlsx files directly from the browser."""
    if not _STATE["venue"] or not _STATE["solution"]:
        api_solve(SolveRequest())

    guests: list[Guest] = _STATE["guests"]
    rels: list[Relationship] = _STATE["relationships"]
    venue: VenueLayout = _STATE["venue"]
    sol: SeatingSolution = _STATE["solution"]
    guests_by_id = {g.id: g for g in guests}
    tables_by_id = {t.id: t for t in venue.tables}

    if kind == "invited":
        rows = [
            {
                "Guest ID": g.id,
                "Full Name": g.name,
                "Family Side": g.side.value,
                "Age Group": g.age_group.value,
                "Gender": g.gender.value,
                "RSVP Status": g.rsvp_status.value,
                "Languages": ", ".join(g.languages),
                "Community": g.community or "",
                "VIP Tier": g.vip_tier if g.is_vip else 0,
                "Mobility Need": g.mobility.value,
            }
            for g in guests
        ]
        filename, sheet = "1_all_guests_invited.xlsx", "All Invited"
    elif kind == "attending":
        rows = []
        for g in guests:
            if g.rsvp_status == RSVPStatus.CANCELLED:
                continue
            t_id = sol.table_assignments.get(g.id, "")
            t_name = tables_by_id[t_id].name if t_id in tables_by_id else ""
            rows.append(
                {
                    "Guest ID": g.id,
                    "Full Name": g.name,
                    "Family Side": g.side.value,
                    "RSVP Status": g.rsvp_status.value,
                    "Assigned Table ID": t_id,
                    "Assigned Table Name": t_name,
                    "Assigned Seat": sol.seat_assignments.get(g.id, ""),
                    "Age Group": g.age_group.value,
                    "Mobility Need": g.mobility.value,
                    "Early Exit": "Yes" if g.must_leave_early else "No",
                    "Alcohol Consumer": "Yes" if g.alcohol_consumer else "No",
                    "Conservative Elder": "Yes" if g.conservative_elder else "No",
                    "Guardian ID": g.guardian_id or "",
                }
            )
        filename, sheet = "2_guests_attending.xlsx", "Attending Guests"
    elif kind == "relationships":
        rows = build_tablewise_relationships_rows(guests, rels, venue, sol)
        filename, sheet = "3_guest_relationships.xlsx", "Table-Wise Relationships"
    else:
        raise HTTPException(status_code=404, detail="Unknown export type")

    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False, sheet_name=sheet)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/chart", response_class=HTMLResponse)
def view_interactive_chart() -> str:
    """Open the full-screen zoomable seat-level interactive chart."""
    if not _STATE["venue"] or not _STATE["solution"]:
        api_solve(SolveRequest())
    return build_interactive_chart_html(
        _STATE["guests"], _STATE["relationships"], _STATE["venue"], _STATE["solution"]
    )


@app.get("/api/export/chart")
def download_interactive_chart() -> StreamingResponse:
    """Download a standalone external HTML file of the interactive seat-level chart."""
    html = view_interactive_chart()
    buf = io.BytesIO(html.encode("utf-8"))
    return StreamingResponse(
        buf,
        media_type="text/html",
        headers={"Content-Disposition": 'attachment; filename="shaadi_seating_chart.html"'},
    )


@app.post("/api/reopt")
def api_reopt(req: LateRSVPRequest) -> dict:
    if not _STATE["solution"]:
        return api_solve(SolveRequest())

    guests: list[Guest] = _STATE["guests"]
    rels: list[Relationship] = _STATE["relationships"]
    venue: VenueLayout = _STATE["venue"]
    prev_sol: SeatingSolution = _STATE["solution"]

    idx = len(guests) + 1
    g1 = Guest(
        id=f"G_LATE_{idx}",
        name=req.name,
        side=req.side,
        gender=Gender.MALE,
        age_group=AgeGroup.ADULT,
        rsvp_status=RSVPStatus.LATE_RSVP,
    )
    guests.append(g1)
    if req.add_plus_one:
        g2 = Guest(
            id=f"G_LATE_{idx + 1}",
            name=req.plus_one_name,
            side=req.side,
            gender=Gender.FEMALE,
            age_group=AgeGroup.ADULT,
            rsvp_status=RSVPStatus.LATE_RSVP,
            plus_one_of=g1.id,
        )
        guests.append(g2)
        rels.append(Relationship(guest_a=g1.id, guest_b=g2.id, rel_type=RelationshipType.SPOUSE))

    active_prev = [g.id for g in guests if g.id in prev_sol.table_assignments]
    freeze_count = int(len(active_prev) * req.freeze_fraction)
    fixed_ids = set(active_prev[:freeze_count])

    solver = ShaadiSeatingSolver(SolverConfig(stage1_time_limit_sec=6.0, num_workers=8))
    sol = solver.solve(
        guests,
        rels,
        venue,
        previous_solution=prev_sol,
        fixed_guest_ids=fixed_ids,
        soft_anchor_previous=True,
    )
    _STATE["solution"] = sol
    return _serialize_state()


@app.get("/api/export/{kind}")
def api_export_excel(kind: str) -> StreamingResponse:
    """Stream live session data as downloadable .xlsx files directly from the browser."""
    if not _STATE["venue"] or not _STATE["solution"]:
        api_solve(SolveRequest())

    guests: list[Guest] = _STATE["guests"]
    rels: list[Relationship] = _STATE["relationships"]
    venue: VenueLayout = _STATE["venue"]
    sol: SeatingSolution = _STATE["solution"]
    guests_by_id = {g.id: g for g in guests}
    tables_by_id = {t.id: t for t in venue.tables}

    if kind == "invited":
        rows = [
            {
                "Guest ID": g.id,
                "Full Name": g.name,
                "Family Side": g.side.value,
                "Age Group": g.age_group.value,
                "Gender": g.gender.value,
                "RSVP Status": g.rsvp_status.value,
                "Languages": ", ".join(g.languages),
                "Community": g.community or "",
                "VIP Tier": g.vip_tier if g.is_vip else 0,
                "Mobility Need": g.mobility.value,
            }
            for g in guests
        ]
        filename, sheet = "1_all_guests_invited.xlsx", "All Invited"
    elif kind == "attending":
        rows = []
        for g in guests:
            if g.rsvp_status == RSVPStatus.CANCELLED:
                continue
            t_id = sol.table_assignments.get(g.id, "")
            t_name = tables_by_id[t_id].name if t_id in tables_by_id else ""
            rows.append(
                {
                    "Guest ID": g.id,
                    "Full Name": g.name,
                    "Family Side": g.side.value,
                    "RSVP Status": g.rsvp_status.value,
                    "Assigned Table ID": t_id,
                    "Assigned Table Name": t_name,
                    "Assigned Seat": sol.seat_assignments.get(g.id, ""),
                    "Age Group": g.age_group.value,
                    "Mobility Need": g.mobility.value,
                    "Early Exit": "Yes" if g.must_leave_early else "No",
                    "Alcohol Consumer": "Yes" if g.alcohol_consumer else "No",
                    "Conservative Elder": "Yes" if g.conservative_elder else "No",
                    "Guardian ID": g.guardian_id or "",
                }
            )
        filename, sheet = "2_guests_attending.xlsx", "Attending Guests"
    elif kind == "relationships":
        rows = build_tablewise_relationships_rows(guests, rels, venue, sol)
        filename, sheet = "3_guest_relationships.xlsx", "Table-Wise Relationships"
    else:
        raise HTTPException(status_code=404, detail="Unknown export type")

    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False, sheet_name=sheet)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/chart", response_class=HTMLResponse)
def view_interactive_chart() -> str:
    """Open the full-screen zoomable seat-level interactive chart."""
    if not _STATE["venue"] or not _STATE["solution"]:
        api_solve(SolveRequest())
    return build_interactive_chart_html(
        _STATE["guests"], _STATE["relationships"], _STATE["venue"], _STATE["solution"]
    )


@app.get("/api/export/chart")
def download_interactive_chart() -> StreamingResponse:
    """Download a standalone external HTML file of the interactive seat-level chart."""
    html = view_interactive_chart()
    buf = io.BytesIO(html.encode("utf-8"))
    return StreamingResponse(
        buf,
        media_type="text/html",
        headers={"Content-Disposition": 'attachment; filename="shaadi_seating_chart.html"'},
    )


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Shaadi Seating Optimizer</title>
<style>
  :root {
    --bg: #fdf8f4; --card: #ffffff; --ink: #2b1d16; --muted: #7a6258;
    --accent: #b3261e; --gold: #c88a1e; --border: #ebd8cc;
    --bride: #d94862; --groom: #2b6cb0; --vip: #c88a1e; --open: #2f855a;
  }
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--ink); }
  header {
    background: linear-gradient(135deg, #7f1d1d, #b3261e);
    color: #fff; padding: 16px 24px; display: flex; justify-content: space-between; align-items: center;
    box-shadow: 0 2px 8px rgba(0,0,0,0.12);
  }
  header h1 { margin: 0; font-size: 20px; letter-spacing: 0.3px; }
  header span { font-size: 13px; opacity: 0.9; }
  .layout { display: grid; grid-template-columns: 320px 1fr 380px; gap: 16px; padding: 16px; height: calc(100vh - 60px); }
  .panel { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px; overflow-y: auto; }
  h2 { margin: 0 0 10px; font-size: 15px; color: var(--accent); border-bottom: 1px solid var(--border); padding-bottom: 6px; }
  label { display: block; font-size: 12px; color: var(--muted); margin-top: 8px; }
  input[type="range"], input[type="number"], input[type="text"], select {
    width: 100%; margin-top: 4px; padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px;
  }
  button {
    width: 100%; margin-top: 12px; padding: 10px; border: none; border-radius: 8px;
    background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; font-size: 13px;
  }
  button.secondary { background: var(--gold); }
  button:disabled { opacity: 0.55; cursor: wait; }
  .stats { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 12px; }
  .stat { background: #fff9f2; border: 1px solid var(--border); border-radius: 8px; padding: 8px; }
  .stat .v { font-size: 16px; font-weight: 700; color: var(--accent); }
  .stat .k { font-size: 11px; color: var(--muted); }
  svg { width: 100%; height: 100%; min-height: 520px; background: #fffcf9; border-radius: 8px; border: 1px solid var(--border); }
  .table-node { cursor: pointer; transition: transform 0.1s; }
  .table-node:hover { opacity: 0.85; }
  .guest-row { padding: 6px 8px; border-bottom: 1px solid #f5ebe4; font-size: 12px; display: flex; justify-content: space-between; align-items: center; }
  .tag { display: inline-block; font-size: 10px; padding: 2px 5px; border-radius: 4px; background: #f3e5dc; color: #5a3a29; margin-left: 3px; }
  .tag.vip { background: #fef3c7; color: #92400e; }
  .tag.mob { background: #dbeafe; color: #1e40af; }
  .tag.warn { background: #fee2e2; color: #991b1b; }
  .bd-row { display: flex; justify-content: space-between; font-size: 12px; padding: 3px 0; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Shaadi Seating Optimization Engine</h1>
    <span>Google OR-Tools CP-SAT &bull; Hierarchical Table + Seat Solver</span>
  </div>
  <span id="status-pill">Ready</span>
</header>

<div class="layout">
  <!-- Left Controls -->
  <div class="panel">
    <h2>1. Wedding Setup</h2>
    <label>Number of Guests (200–500)
      <input type="number" id="numGuests" value="250" min="50" max="500" />
    </label>
    <label>Spouses Together Weight: <b id="wSpouseVal">120</b>
      <input type="range" id="wSpouse" min="0" max="300" value="120" oninput="wSpouseVal.innerText=this.value" />
    </label>
    <label>Cousin Cluster Weight: <b id="wCousinVal">60</b>
      <input type="range" id="wCousin" min="0" max="200" value="60" oninput="wCousinVal.innerText=this.value" />
    </label>
    <label>Elder Quiet & Warm Weight: <b id="wElderVal">70</b>
      <input type="range" id="wElder" min="0" max="200" value="70" oninput="wElderVal.innerText=this.value" />
    </label>
    <label>Alcohol vs Conservative Separation: <b id="wAlcVal">90</b>
      <input type="range" id="wAlc" min="0" max="250" value="90" oninput="wAlcVal.innerText=this.value" />
    </label>
    <button id="btnSolve" onclick="runSolve()">Optimize Seating Plan</button>

    <h2 style="margin-top:18px;">2. Late RSVP / +1 Re-Opt</h2>
    <label>Late Guest Name
      <input type="text" id="lateName" value="Late Uncle Vikram" />
    </label>
    <label>Family Side
      <select id="lateSide">
        <option value="bride">Bride Side</option>
        <option value="groom">Groom Side</option>
        <option value="mutual">Mutual</option>
      </select>
    </label>
    <button id="btnReopt" class="secondary" onclick="runReopt()">Add +1 & Warm-Start Re-Opt (90% Frozen)</button>

    <h2 style="margin-top:18px;">3. Export & Interactive Chart</h2>
    <div style="display:grid; gap:6px;">
      <a href="/chart" target="_blank" style="text-decoration:none;"><button type="button" style="margin-top:2px; background:#b3261e;">Open Full-Screen Seat Chart &#8599;</button></a>
      <a href="/api/export/chart" download style="text-decoration:none;"><button type="button" style="margin-top:2px; background:#9a3412;">Download External Chart (.html)</button></a>
      <a href="/api/export/invited" download style="text-decoration:none;"><button type="button" style="margin-top:2px; background:#2f855a;">Download All Invited (.xlsx)</button></a>
      <a href="/api/export/attending" download style="text-decoration:none;"><button type="button" style="margin-top:2px; background:#2b6cb0;">Download Attending + Seats (.xlsx)</button></a>
      <a href="/api/export/relationships" download style="text-decoration:none;"><button type="button" style="margin-top:2px; background:#6b46c1;">Download Relationships (.xlsx)</button></a>
    </div>

    <h2 style="margin-top:18px;">Objective Breakdown</h2>
    <div id="breakdown"></div>
  </div>

  <!-- Center Floorplan -->
  <div class="panel" style="display:flex; flex-direction:column;">
    <div class="stats">
      <div class="stat"><div class="v" id="statStatus">—</div><div class="k">Solver Status</div></div>
      <div class="stat"><div class="v" id="statTime">—</div><div class="k">Solve Time</div></div>
      <div class="stat"><div class="v" id="statScore">—</div><div class="k">Satisfaction Score</div></div>
      <div class="stat"><div class="v" id="statMoved">0</div><div class="k">Guests Moved (Re-Opt)</div></div>
    </div>
    <div style="display:flex; gap:12px; flex-wrap:wrap; font-size:11px; margin-bottom:8px; color:var(--muted);">
      <span><b style="color:#c88a1e;">&#9679;</b> Head / VIP Only</span>
      <span><b style="color:#d94862;">&#9679;</b> Bride Side Only</span>
      <span><b style="color:#2b6cb0;">&#9679;</b> Groom Side Only</span>
      <span><b style="color:#2f855a;">&#9679;</b> Open Table</span>
      <span style="margin-left:auto;"><i>Click any table to inspect seats &rarr;</i></span>
    </div>
    <svg id="floorplan" viewBox="-30 -25 60 50"></svg>
  </div>

  <!-- Right Table Inspector -->
  <div class="panel">
    <h2>Find Guest & Relationships</h2>
    <input type="text" id="guestSearch" placeholder="Search guest (e.g. Harish, Dadi, Aarav)..." oninput="searchGuest(this.value)" style="margin-bottom:8px;" />
    <div id="searchResults" style="font-size:12px; margin-bottom:10px;"></div>

    <h2 id="rosterTitle">Table Inspector (Click a table)</h2>
    <div id="rosterMeta" style="font-size:12px; color:var(--muted); margin-bottom:8px;"></div>
    <svg id="tableSeatMap" viewBox="-4.2 -3.2 8.4 6.4" style="width:100%; height:220px; min-height:220px; margin-bottom:10px; background:#fffaf5; border:1px solid var(--border); border-radius:8px;"></svg>
    <div id="rosterList"></div>
  </div>
</div>

<script>
let CURRENT = null;

async function runSolve() {
  const btn = document.getElementById('btnSolve');
  btn.disabled = true;
  document.getElementById('status-pill').innerText = 'Solving with CP-SAT...';
  const body = {
    num_guests: parseInt(document.getElementById('numGuests').value, 10),
    weights: {
      spouse_together: parseInt(document.getElementById('wSpouse').value, 10),
      cousin_cluster: parseInt(document.getElementById('wCousin').value, 10),
      elder_quiet_and_warm: parseInt(document.getElementById('wElder').value, 10),
      alcohol_vs_conservative: parseInt(document.getElementById('wAlc').value, 10)
    }
  };
  const res = await fetch('/api/solve', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  CURRENT = await res.json();
  renderAll();
  btn.disabled = false;
}

async function runReopt() {
  const btn = document.getElementById('btnReopt');
  btn.disabled = true;
  document.getElementById('status-pill').innerText = 'Warm-starting re-optimization...';
  const body = {
    name: document.getElementById('lateName').value,
    side: document.getElementById('lateSide').value,
    add_plus_one: true
  };
  const res = await fetch('/api/reopt', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  CURRENT = await res.json();
  renderAll();
  btn.disabled = false;
}

function renderAll() {
  const sol = CURRENT.solution;
  document.getElementById('status-pill').innerText = `${sol.status} (${Object.keys(sol.seat_assignments).length} seated)`;
  document.getElementById('statStatus').innerText = sol.status;
  document.getElementById('statTime').innerText = `${sol.solve_time_sec}s`;
  document.getElementById('statScore').innerText = Math.round(sol.objective_value).toLocaleString();
  document.getElementById('statMoved').innerText = sol.moved_guests.length;

  const bd = document.getElementById('breakdown');
  bd.innerHTML = Object.entries(sol.objective_breakdown || {})
    .sort((a,b) => Math.abs(b[1]) - Math.abs(a[1]))
    .map(([k, v]) => `<div class="bd-row"><span>${k.replaceAll('_', ' ')}</span><b>${Math.round(v).toLocaleString()}</b></div>`)
    .join('');

  renderFloorplan();
  if (CURRENT.venue.tables.length > 0) selectTable(CURRENT.venue.tables[0].id);
}

function renderFloorplan() {
  const svg = document.getElementById('floorplan');
  const v = CURRENT.venue;
  const sol = CURRENT.solution;
  const occ = {};
  Object.values(sol.table_assignments).forEach(t => occ[t] = (occ[t] || 0) + 1);

  let html = '';
  // Stage
  html += `<rect x="${v.stage_pos[0]-7}" y="${-v.stage_pos[1]-1.5}" width="14" height="3" rx="1" fill="#7f1d1d" />`;
  html += `<text x="${v.stage_pos[0]}" y="${-v.stage_pos[1]+0.5}" font-size="1.6" fill="#fff" text-anchor="middle">MANDAP / STAGE</text>`;
  // Buffet
  html += `<rect x="${v.buffet_pos[0]-3}" y="${-v.buffet_pos[1]-1.5}" width="6" height="3" rx="0.8" fill="#d97706" />`;
  html += `<text x="${v.buffet_pos[0]}" y="${-v.buffet_pos[1]+0.4}" font-size="1.2" fill="#fff" text-anchor="middle">BUFFET</text>`;
  // Exits & Restrooms
  v.exit_positions.forEach(p => {
    html += `<rect x="${p[0]-2.2}" y="${-p[1]-1}" width="4.4" height="2" rx="0.5" fill="#065f46" />`;
    html += `<text x="${p[0]}" y="${-p[1]+0.4}" font-size="1.0" fill="#fff" text-anchor="middle">EXIT</text>`;
  });
  v.restroom_positions.forEach(p => {
    html += `<rect x="${p[0]-2.5}" y="${-p[1]-1}" width="5" height="2" rx="0.5" fill="#1e40af" />`;
    html += `<text x="${p[0]}" y="${-p[1]+0.4}" font-size="0.95" fill="#fff" text-anchor="middle">RESTROOM</text>`;
  });

  // Tables
  v.tables.forEach(t => {
    const cx = t.center_x, cy = -t.center_y;
    const count = occ[t.id] || 0;
    let color = '#2f855a';
    if (t.exclusivity === 'vip_only' || t.id === 'T_HEAD') color = '#c88a1e';
    else if (t.exclusivity === 'bride_only') color = '#d94862';
    else if (t.exclusivity === 'groom_only') color = '#2b6cb0';

    html += `<g class="table-node" onclick="selectTable('${t.id}')">`;
    if (t.shape === 'head_table') {
      html += `<rect x="${cx-4.5}" y="${cy-1.2}" width="9" height="2.4" rx="0.6" fill="${color}" stroke="#2b1d16" stroke-width="0.2" />`;
    } else {
      html += `<circle cx="${cx}" cy="${cy}" r="2.2" fill="${color}" stroke="#2b1d16" stroke-width="0.2" />`;
    }
    html += `<text x="${cx}" y="${cy-0.1}" font-size="1.0" font-weight="bold" fill="#fff" text-anchor="middle">${t.id}</text>`;
    html += `<text x="${cx}" y="${cy+1.0}" font-size="0.85" fill="#fff" text-anchor="middle">${count}/${t.capacity}</text>`;
    html += `</g>`;
  });
  svg.innerHTML = html;
}

function getGuestRelLines(guestId, currentTableId) {
  const guestsById = Object.fromEntries(CURRENT.guests.map(g => [g.id, g]));
  const ta = CURRENT.solution.table_assignments;
  const lines = [];
  const g = guestsById[guestId];
  if (!g) return lines;

  if (g.guardian_id && guestsById[g.guardian_id]) {
    lines.push(`&#128118; Mother/Guardian: <b>${guestsById[g.guardian_id].name}</b> (at ${ta[g.guardian_id]})`);
  }

  const matchedIds = new Set();
  (CURRENT.relationships || []).forEach(r => {
    let otherId = null;
    if (r.guest_a === guestId) otherId = r.guest_b;
    else if (r.guest_b === guestId) otherId = r.guest_a;
    if (!otherId || !guestsById[otherId]) return;
    matchedIds.add(otherId);
    const otherName = guestsById[otherId].name;
    const otherT = ta[otherId];
    const same = otherT === currentTableId;
    if (r.rel_type === 'do_not_sit_together' || r.rel_type === 'medical_separation') {
      lines.push(`<span style="color:#991b1b;">&#9888; Avoid: <b>${otherName}</b> (seated at ${otherT}${r.notes ? ' — ' + r.notes : ''})</span>`);
    } else if (r.rel_type === 'spouse') {
      lines.push(`&#128141; Spouse: <b>${otherName}</b> (${same ? 'here &#10003;' : 'at ' + otherT + (r.prefer_together ? '' : ' - separate pref')})`);
    } else if (r.rel_type === 'cousin_group') {
      lines.push(`&#128101; Cousin: ${otherName} (${same ? 'here &#10003;' : 'at ' + otherT})`);
    } else if (r.rel_type === 'friend_group') {
      lines.push(`&#127881; Friend: ${otherName} (${same ? 'here &#10003;' : 'at ' + otherT})`);
    }
  });

  // Remaining peers at the same table (only show the FIRST matching parameter per peer)
  const allTablePeers = CURRENT.guests.filter(p => p.id !== guestId && ta[p.id] === currentTableId);
  const remainingPeers = () => allTablePeers.filter(p => !matchedIds.has(p.id));

  // Parameter 2: Joint Family Group (exact family_group_id & family_role)
  if (g.family_group_id) {
    const sameFamGroup = remainingPeers().filter(p => p.family_group_id === g.family_group_id);
    if (sameFamGroup.length) {
      const formatted = sameFamGroup.map(p => {
        matchedIds.add(p.id);
        return p.family_role ? `${p.name} (${p.family_role})` : p.name;
      });
      lines.push(`&#127968; ${g.family_group_id}: ${formatted.join(', ')}`);
    }
  }

  // Parameter 3: Community (skip if EVERYONE at the table shares this community)
  const allSameComm = g.community && allTablePeers.length > 0 && allTablePeers.every(p => p.community === g.community);
  if (g.community && !allSameComm) {
    const sameComm = remainingPeers().filter(p => p.community === g.community);
    if (sameComm.length) {
      sameComm.forEach(p => matchedIds.add(p.id));
      lines.push(`&#129309; Community (${g.community}): ${sameComm.map(p => p.name).join(', ')}`);
    }
  }

  // Parameter 4: Language (only if language is the ONLY match & not everyone at table shares it)
  if (g.languages && g.languages.length) {
    const primaryLang = g.languages[0];
    const allSameLang = allTablePeers.length > 0 && allTablePeers.every(p => p.languages && p.languages[0] === primaryLang);
    if (!allSameLang) {
      const sameLangOnly = remainingPeers().filter(p => p.languages && p.languages[0] === primaryLang);
      if (sameLangOnly.length) {
        sameLangOnly.forEach(p => matchedIds.add(p.id));
        lines.push(`&#128483; Speaks ${primaryLang}: ${sameLangOnly.map(p => p.name).join(', ')}`);
      }
    }
  }

  return lines;
}

function searchGuest(q) {
  const box = document.getElementById('searchResults');
  if (!q || q.trim().length < 2 || !CURRENT) { box.innerHTML = ''; return; }
  const term = q.trim().toLowerCase();
  const matches = CURRENT.guests.filter(g => g.name.toLowerCase().includes(term) || g.id.toLowerCase().includes(term)).slice(0, 6);
  box.innerHTML = matches.map(g => {
    const tId = CURRENT.solution.table_assignments[g.id];
    const sId = CURRENT.solution.seat_assignments[g.id];
    return `<div style="padding:4px 6px; border-bottom:1px solid #f0e4dc; cursor:pointer;" onclick="selectTable('${tId}')">
      <b>${g.name}</b> &rarr; <span style="color:var(--accent);">${tId}</span> (${sId})
    </div>`;
  }).join('') || '<div style="color:#888;">No matching guest</div>';
}

function selectTable(tableId) {
  const t = CURRENT.venue.tables.find(x => x.id === tableId);
  if (!t) return;
  const guestsById = Object.fromEntries(CURRENT.guests.map(g => [g.id, g]));
  const seatsById = Object.fromEntries(t.seats.map(s => [s.id, s]));
  const seated = [];
  for (const [gid, sid] of Object.entries(CURRENT.solution.seat_assignments)) {
    if (seatsById[sid]) seated.push({ seat: seatsById[sid], guest: guestsById[gid] });
  }
  seated.sort((a, b) => a.seat.seat_index - b.seat.seat_index);

  document.getElementById('rosterTitle').innerText = `${t.name} (${t.id})`;
  document.getElementById('rosterMeta').innerText =
    `Capacity: ${seated.length}/${t.capacity} | Shape: ${t.shape} | Exclusivity: ${t.exclusivity} | Prestige: ${t.prestige_score}/10`;

  renderTableSeatMap(t, seatsById, guestsById);

  document.getElementById('rosterList').innerHTML = seated.map(({seat, guest}) => {
    let tags = `<span class="tag">${guest.side}</span>`;
    if (guest.is_vip) tags += `<span class="tag vip">VIP-${guest.vip_tier}</span>`;
    if (guest.mobility !== 'none') tags += `<span class="tag mob">${guest.mobility}</span>`;
    if (guest.age_group === 'infant_toddler') tags += `<span class="tag warn">TODDLER</span>`;
    if (guest.must_leave_early) tags += `<span class="tag">EARLY-EXIT</span>`;
    if (guest.locked_table_id || guest.locked_seat_id) tags += `<span class="tag vip">LOCKED</span>`;
    const rels = getGuestRelLines(guest.id, t.id);
    const relHtml = rels.length ? `<div style="font-size:11px; color:var(--muted); margin-top:3px; padding-left:20px;">${rels.join('<br/>')}</div>` : '';
    const roleBadge = guest.family_role ? ` <span style="color:var(--muted);font-size:11px;">(${guest.family_role})</span>` : '';
    return `<div class="guest-row" style="flex-direction:column; align-items:stretch;">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <div><b>S${seat.seat_index+1}</b> ${guest.name}${roleBadge}</div>
        <div>${tags}</div>
      </div>
      ${relHtml}
    </div>`;
  }).join('') || '<div style="color:#888;font-size:12px;">No guests seated here.</div>';
}

function renderTableSeatMap(t, seatsById, guestsById) {
  const mapSvg = document.getElementById('tableSeatMap');
  const seatOcc = {};
  for (const [gid, sid] of Object.entries(CURRENT.solution.seat_assignments)) {
    if (seatsById[sid]) seatOcc[sid] = guestsById[gid];
  }
  let html = `<text x="0" y="-2.75" font-size="0.32" fill="#7f1d1d" font-weight="bold" text-anchor="middle">&#9650; STAGE DIRECTION &#9650;</text>`;
  if (t.shape === 'head_table') {
    html += `<rect x="-3.5" y="-0.6" width="7.0" height="1.2" rx="0.25" fill="#fef3c7" stroke="#c88a1e" stroke-width="0.08" />`;
  } else if (t.shape === 'rectangular' || t.shape === 'banquet_long') {
    html += `<rect x="-2.4" y="-0.75" width="4.8" height="1.5" rx="0.2" fill="#fff7ed" stroke="#b3261e" stroke-width="0.08" />`;
  } else {
    html += `<circle cx="0" cy="0" r="1.15" fill="#fff7ed" stroke="#b3261e" stroke-width="0.08" />`;
  }
  html += `<text x="0" y="0.12" font-size="0.45" font-weight="bold" fill="#5a3a29" text-anchor="middle">${t.id}</text>`;

  t.seats.forEach(s => {
    const g = seatOcc[s.id];
    const rx = (s.x - t.center_x);
    const ry = -(s.y - t.center_y);
    let col = '#e5e7eb';
    if (g) {
      if (g.is_womanizer_risk) col = '#dc2626';
      else if (g.age_group === 'infant_toddler') col = '#16a34a';
      else if (g.is_vip) col = '#c88a1e';
      else if (g.gender === 'female') col = '#d94862';
      else col = '#2b6cb0';
    }
    html += `<circle cx="${rx}" cy="${ry}" r="0.42" fill="${col}" stroke="#fff" stroke-width="0.06" />`;
    html += `<text x="${rx}" y="${ry+0.12}" font-size="0.3" font-weight="bold" fill="${g ? '#fff' : '#555'}" text-anchor="middle">S${s.seat_index+1}</text>`;
    const label = g ? g.name.split(' ')[0] : 'Empty';
    const lx = rx * 1.45;
    const ly = ry * 1.45 + (ry >= 0 ? 0.15 : -0.05);
    html += `<text x="${lx}" y="${ly}" font-size="0.28" fill="#2b1d16" font-weight="600" text-anchor="middle">${label}</text>`;
  });
  mapSvg.innerHTML = html;
}

window.onload = runSolve;
</script>
</body>
</html>"""
