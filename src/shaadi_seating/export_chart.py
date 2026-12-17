"""Standalone interactive HTML/SVG seat-level floorplan chart generator."""

from __future__ import annotations

import json
from pathlib import Path
from shaadi_seating.models import Guest, RSVPStatus, Relationship, SeatingSolution, VenueLayout


def build_interactive_chart_html(
    guests: list[Guest],
    relationships: list[Relationship],
    venue: VenueLayout,
    solution: SeatingSolution,
) -> str:
    """Return a self-contained interactive HTML file visualizing every table and individual seat."""
    payload = {
        "venue": venue.model_dump(mode="json"),
        "guests": [g.model_dump(mode="json") for g in guests if g.rsvp_status != RSVPStatus.CANCELLED],
        "relationships": [r.model_dump(mode="json") for r in relationships],
        "solution": solution.model_dump(mode="json"),
    }
    data_json = json.dumps(payload)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Interactive Shaadi Seat-Level Chart — {venue.name}</title>
<style>
  * {{ box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  body {{ margin: 0; background: #fdf8f4; color: #2b1d16; display: flex; flex-direction: column; height: 100vh; overflow: hidden; }}
  header {{
    background: linear-gradient(135deg, #7f1d1d, #b3261e); color: #fff;
    padding: 10px 18px; display: flex; align-items: center; gap: 14px; flex-wrap: wrap;
  }}
  header h1 {{ margin: 0; font-size: 17px; }}
  .toolbar {{ display: flex; gap: 8px; align-items: center; margin-left: auto; }}
  .toolbar input {{ padding: 5px 10px; border-radius: 6px; border: none; font-size: 12px; width: 220px; }}
  .toolbar button {{
    padding: 5px 10px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.4);
    background: rgba(255,255,255,0.15); color: #fff; cursor: pointer; font-size: 12px; font-weight: 600;
  }}
  .main {{ display: grid; grid-template-columns: 1fr 340px; flex: 1; min-height: 0; }}
  .canvas-wrap {{ position: relative; background: #fffcf9; overflow: hidden; cursor: grab; }}
  .canvas-wrap:active {{ cursor: grabbing; }}
  svg {{ width: 100%; height: 100%; display: block; }}
  .legend {{
    position: absolute; bottom: 12px; left: 12px; background: rgba(255,255,255,0.95);
    border: 1px solid #ebd8cc; border-radius: 8px; padding: 8px 12px; font-size: 11px;
    display: flex; gap: 12px; flex-wrap: wrap; box-shadow: 0 2px 8px rgba(0,0,0,0.08);
  }}
  .dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 4px; vertical-align: middle; }}
  .tooltip {{
    position: fixed; pointer-events: none; background: #2b1d16; color: #fff;
    padding: 7px 10px; border-radius: 6px; font-size: 12px; display: none; z-index: 50; max-width: 260px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.2);
  }}
  .sidebar {{ background: #fff; border-left: 1px solid #ebd8cc; padding: 14px; overflow-y: auto; }}
  .sidebar h2 {{ margin: 0 0 8px; font-size: 15px; color: #b3261e; border-bottom: 1px solid #ebd8cc; padding-bottom: 6px; }}
  .seat-card {{ padding: 6px 8px; border-bottom: 1px solid #f5ebe4; font-size: 12px; }}
  .seat-card.hl {{ background: #fef3c7; }}
</style>
</head>
<body>
<header>
  <h1>Interactive Seat-Level Shaadi Chart</h1>
  <span style="font-size:12px; opacity:0.9;">Scroll to zoom &bull; Drag to pan &bull; Click any seat or table</span>
  <div class="toolbar" style="position:relative;">
    <input type="text" id="searchBox" placeholder="Search guest (e.g. Bunty, Harish)..." oninput="highlightSearch(this.value)" onkeydown="if(event.key==='Enter') jumpToFirstMatch()" />
    <div id="chartSearchResults" style="position:absolute; top:32px; left:0; width:260px; background:#fff; color:#2b1d16; border:1px solid #ebd8cc; border-radius:6px; box-shadow:0 4px 12px rgba(0,0,0,0.2); z-index:100; display:none; max-height:220px; overflow-y:auto;"></div>
    <button onclick="zoomBy(0.8)">+</button>
    <button onclick="zoomBy(1.25)">-</button>
    <button onclick="resetView()">Reset</button>
  </div>
</header>

<div class="main">
  <div class="canvas-wrap" id="wrap">
    <svg id="chart" viewBox="-30 -25 60 50"></svg>
    <div class="legend">
      <span><span class="dot" style="background:#2b6cb0;"></span>Male</span>
      <span><span class="dot" style="background:#d94862;"></span>Female</span>
      <span><span class="dot" style="background:#c88a1e;"></span>VIP / Head</span>
      <span><span class="dot" style="background:#16a34a;"></span>Toddler</span>
      <span><span class="dot" style="background:#dc2626;"></span>Drunk/Risk (3.5m No-Women Zone)</span>
      <span><span class="dot" style="background:#e5e7eb; border:1px solid #9ca3af;"></span>Empty Seat</span>
    </div>
  </div>
  <div class="sidebar">
    <h2 id="sideTitle">Click a Table or Seat</h2>
    <div id="sideMeta" style="font-size:12px; color:#7a6258; margin-bottom:10px;"></div>
    <div id="sideList"></div>
  </div>
</div>
<div class="tooltip" id="tip"></div>

<script>
const DATA = {data_json};
const guestsById = Object.fromEntries(DATA.guests.map(g => [g.id, g]));
const seatOccupant = {{}};
for (const [gid, sid] of Object.entries(DATA.solution.seat_assignments)) {{
  seatOccupant[sid] = guestsById[gid];
}}

let vb = {{ x: -30, y: -25, w: 60, h: 50 }};
const svg = document.getElementById('chart');
const wrap = document.getElementById('wrap');
const tip = document.getElementById('tip');
let selectedSeatId = null;
let searchTerm = '';

function updateVB() {{ svg.setAttribute('viewBox', `${{vb.x}} ${{vb.y}} ${{vb.w}} ${{vb.h}}`); }}
function zoomBy(f) {{
  const cx = vb.x + vb.w / 2, cy = vb.y + vb.h / 2;
  vb.w *= f; vb.h *= f; vb.x = cx - vb.w / 2; vb.y = cy - vb.h / 2; updateVB();
}}
function resetView() {{ vb = {{ x: -30, y: -25, w: 60, h: 50 }}; updateVB(); }}

wrap.addEventListener('wheel', e => {{
  e.preventDefault();
  zoomBy(e.deltaY > 0 ? 1.12 : 0.89);
}}, {{ passive: false }});

let dragging = false, startPt = null;
wrap.addEventListener('mousedown', e => {{ dragging = true; startPt = {{ x: e.clientX, y: e.clientY }}; }});
window.addEventListener('mouseup', () => dragging = false);
window.addEventListener('mousemove', e => {{
  if (!dragging) return;
  const dx = (e.clientX - startPt.x) * (vb.w / wrap.clientWidth);
  const dy = (e.clientY - startPt.y) * (vb.h / wrap.clientHeight);
  vb.x -= dx; vb.y -= dy; startPt = {{ x: e.clientX, y: e.clientY }}; updateVB();
}});

function seatColor(g) {{
  if (!g) return '#e5e7eb';
  if (g.is_womanizer_risk) return '#dc2626';
  if (g.age_group === 'infant_toddler') return '#16a34a';
  if (g.is_vip) return '#c88a1e';
  if (g.gender === 'female') return '#d94862';
  return '#2b6cb0';
}}

function render() {{
  const v = DATA.venue;
  let html = '';

  // Landmarks
  html += `<rect x="${{v.stage_pos[0]-7}}" y="${{-v.stage_pos[1]-1.5}}" width="14" height="3" rx="0.8" fill="#7f1d1d" />`;
  html += `<text x="${{v.stage_pos[0]}}" y="${{-v.stage_pos[1]+0.4}}" font-size="1.4" fill="#fff" text-anchor="middle">MANDAP / STAGE</text>`;
  html += `<rect x="${{v.buffet_pos[0]-3}}" y="${{-v.buffet_pos[1]-1.5}}" width="6" height="3" rx="0.6" fill="#d97706" />`;
  html += `<text x="${{v.buffet_pos[0]}}" y="${{-v.buffet_pos[1]+0.4}}" font-size="1.1" fill="#fff" text-anchor="middle">BUFFET</text>`;
  v.exit_positions.forEach(p => {{
    html += `<rect x="${{p[0]-2}}" y="${{-p[1]-1}}" width="4" height="2" rx="0.4" fill="#065f46" />`;
    html += `<text x="${{p[0]}}" y="${{-p[1]+0.35}}" font-size="0.9" fill="#fff" text-anchor="middle">EXIT</text>`;
  }});
  v.restroom_positions.forEach(p => {{
    html += `<rect x="${{p[0]-2.4}}" y="${{-p[1]-1}}" width="4.8" height="2" rx="0.4" fill="#1e40af" />`;
    html += `<text x="${{p[0]}}" y="${{-p[1]+0.35}}" font-size="0.85" fill="#fff" text-anchor="middle">RESTROOM</text>`;
  }});

  // Tables & individual seats
  v.tables.forEach(t => {{
    const cx = t.center_x, cy = -t.center_y;
    if (t.shape === 'head_table') {{
      html += `<rect x="${{cx-4.2}}" y="${{cy-0.8}}" width="8.4" height="1.6" rx="0.4" fill="#fef3c7" stroke="#c88a1e" stroke-width="0.15" onclick="inspectTable('${{t.id}}')" style="cursor:pointer;" />`;
    }} else {{
      html += `<circle cx="${{cx}}" cy="${{cy}}" r="1.15" fill="#fff7ed" stroke="#b3261e" stroke-width="0.12" onclick="inspectTable('${{t.id}}')" style="cursor:pointer;" />`;
    }}
    html += `<text x="${{cx}}" y="${{cy+0.3}}" font-size="0.7" font-weight="bold" fill="#5a3a29" text-anchor="middle" pointer-events="none">${{t.id}}</text>`;

    t.seats.forEach(s => {{
      const g = seatOccupant[s.id];
      const sx = s.x, sy = -s.y;
      const col = seatColor(g);
      const isMatch = searchTerm && g && g.name.toLowerCase().includes(searchTerm);
      const isSel = s.id === selectedSeatId;

      if (g && g.is_womanizer_risk) {{
        html += `<circle cx="${{sx}}" cy="${{sy}}" r="3.5" fill="rgba(220,38,38,0.08)" stroke="#dc2626" stroke-width="0.12" stroke-dasharray="0.3,0.2" pointer-events="none" />`;
      }}

      html += `<circle cx="${{sx}}" cy="${{sy}}" r="${{isMatch || isSel ? 0.55 : 0.44}}" fill="${{col}}" stroke="${{isMatch ? '#facc15' : '#fff'}}" stroke-width="${{isMatch ? 0.2 : 0.08}}" style="cursor:pointer;" onmousemove="showTip(event, '${{s.id}}')" onmouseleave="hideTip()" onclick="inspectTable('${{t.id}}', '${{s.id}}')" />`;
      const seatLabel = `S${{s.seat_index + 1}}`;
      const lx = sx + (sx - cx) * 0.42;
      const ly = sy + (sy - cy) * 0.42;
      html += `<text x="${{lx}}" y="${{ly+0.1}}" font-size="0.28" font-weight="bold" fill="#2b1d16" text-anchor="middle" pointer-events="none">${{seatLabel}}</text>`;
      if (g) {{
        const initials = g.name.split(' ').slice(0,2).map(w => w[0]).join('');
        html += `<text x="${{sx}}" y="${{sy+0.12}}" font-size="0.3" font-weight="bold" fill="#fff" text-anchor="middle" pointer-events="none">${{initials}}</text>`;
      }}
    }});
  }});

  svg.innerHTML = html;
}}

function showTip(e, seatId) {{
  const g = seatOccupant[seatId];
  tip.style.display = 'block';
  tip.style.left = (e.clientX + 12) + 'px';
  tip.style.top = (e.clientY + 12) + 'px';
  if (!g) {{ tip.innerHTML = `<b>${{seatId}}</b><br/>Empty Seat`; return; }}
  tip.innerHTML = `<b>${{g.name}}</b> (${{seatId}})<br/>${{g.family_role || g.age_group}} &bull; ${{g.side}}${{g.is_womanizer_risk ? '<br/><span style="color:#fca5a5;">&#9888; 3.5m No-Women Safety Buffer</span>' : ''}}`;
}}
function hideTip() {{ tip.style.display = 'none'; }}

function highlightSearch(val) {{
  searchTerm = val.trim().toLowerCase();
  const box = document.getElementById('chartSearchResults');
  if (!searchTerm || searchTerm.length < 2) {{
    box.style.display = 'none';
    box.innerHTML = '';
    render();
    return;
  }}
  const matches = DATA.guests.filter(g =>
    g.name.toLowerCase().includes(searchTerm) ||
    (g.family_role && g.family_role.toLowerCase().includes(searchTerm)) ||
    g.id.toLowerCase().includes(searchTerm)
  ).slice(0, 8);

  if (!matches.length) {{
    box.style.display = 'block';
    box.innerHTML = '<div style="padding:8px; font-size:12px; color:#7a6258;">No guest found</div>';
    render();
    return;
  }}

  box.style.display = 'block';
  box.innerHTML = matches.map(g => {{
    const tId = DATA.solution.table_assignments[g.id];
    const sId = DATA.solution.seat_assignments[g.id];
    return `<div style="padding:7px 10px; font-size:12px; border-bottom:1px solid #f5ebe4; cursor:pointer;" onclick="jumpToGuest('${{g.id}}')">
      <b>${{g.name}}</b> &rarr; <span style="color:#b3261e; font-weight:bold;">${{tId}}</span> (${{sId}})
    </div>`;
  }}).join('');
  render();
}}

function jumpToFirstMatch() {{
  if (!searchTerm) return;
  const g = DATA.guests.find(x => x.name.toLowerCase().includes(searchTerm) || x.id.toLowerCase().includes(searchTerm));
  if (g) jumpToGuest(g.id);
}}

function jumpToGuest(guestId) {{
  const tId = DATA.solution.table_assignments[guestId];
  const sId = DATA.solution.seat_assignments[guestId];
  document.getElementById('chartSearchResults').style.display = 'none';
  if (tId) inspectTable(tId, sId, true);
}}

function inspectTable(tableId, seatId = null, autoZoom = true) {{
  selectedSeatId = seatId;
  const t = DATA.venue.tables.find(x => x.id === tableId);
  if (!t) return;
  if (autoZoom) {{
    vb = {{ x: t.center_x - 5.5, y: -t.center_y - 4.5, w: 11, h: 9 }};
    updateVB();
  }}
  render();
  document.getElementById('sideTitle').innerText = `${{t.name}} (${{t.id}})`;
  document.getElementById('sideMeta').innerText = `Shape: ${{t.shape}} | Exclusivity: ${{t.exclusivity}} | Capacity: ${{t.capacity}}`;
  document.getElementById('sideList').innerHTML = t.seats.map(s => {{
    const g = seatOccupant[s.id];
    const hl = s.id === seatId ? 'hl' : '';
    if (!g) return `<div class="seat-card ${{hl}}"><b>S${{s.seat_index+1}}</b> <span style="color:#9ca3af;">(Empty)</span></div>`;
    return `<div class="seat-card ${{hl}}">
      <b>S${{s.seat_index+1}}</b> ${{g.name}} <span style="color:#7a6258;">(${{g.family_role || g.gender}})</span>
      ${{g.is_womanizer_risk ? '<div style="color:#dc2626;font-size:11px;">&#9888; 3.5m No-Women Safety Radius Active</div>' : ''}}
      ${{g.family_group_id ? `<div style="color:#7a6258;font-size:11px;">&#127968; ${{g.family_group_id}}</div>` : ''}}
    </div>`;
  }}).join('');
}}

render();
if (DATA.venue.tables.length) inspectTable(DATA.venue.tables[0].id, null, false);
</script>
</body>
</html>"""


def export_interactive_chart(
    output_path: Path,
    guests: list[Guest],
    relationships: list[Relationship],
    venue: VenueLayout,
    solution: SeatingSolution,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    html = build_interactive_chart_html(guests, relationships, venue, solution)
    output_path.write_text(html, encoding="utf-8")
    return output_path
