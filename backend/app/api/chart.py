"""Backend-rendered HTML seating chart view (/chart and /chart/{event_id})."""

from __future__ import annotations

import html
import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.domain.models import Event, Plan

router = APIRouter(tags=["chart"])


def _resolve_event_and_plan(
    request: Request, event_id: str | None
) -> tuple[Event | None, Plan | None]:
    repo = request.app.state.event_repo
    latest_plans: dict[tuple[str, str], Plan] = getattr(request.app.state, "latest_plans", {})

    if event_id:
        stored = repo.get(event_id)
        if stored is not None:
            return stored.event, latest_plans.get((stored.owner_id, event_id))

    # Fallback: most recent saved plan in memory
    for (owner_id, ev_id), plan in reversed(list(latest_plans.items())):
        stored = repo.get(ev_id)
        if stored is not None:
            return stored.event, plan
    return None, None


def _render_chart_html(event: Event | None, plan: Plan | None) -> str:
    if event is None:
        return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Seating Chart — Shaadi Seating Solver</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #faf7f2; color: #1c1917; margin: 0; padding: 40px 20px; }
    .card { max-width: 640px; margin: 40px auto; background: #fff; border: 1px solid #e7e5e4; border-radius: 20px; padding: 32px; text-align: center; }
    h1 { font-size: 20px; margin: 0 0 8px; }
    p { font-size: 14px; color: #57534e; margin: 0; }
  </style>
</head>
<body>
  <div class="card">
    <h1>No seating plan found yet</h1>
    <p>Create an event and click <strong>Generate plan</strong> in the React workspace (in dev mode) to view the CP-SAT seating chart here.</p>
  </div>
</body>
</html>"""

    member_lookup: dict[str, dict[str, Any]] = {
        m.id: {
            "id": m.id,
            "name": m.name,
            "age": m.age,
            "wheelchair": m.wheelchair,
            "uncertain": m.uncertain,
            "family": fam.name,
        }
        for fam in event.families
        for m in fam.members
    }

    guests_by_table: dict[str, list[dict[str, Any]]] = {t.id: [] for t in event.tables}
    if plan is not None:
        for a in plan.assignments:
            if a.member_id in member_lookup and a.table_id in guests_by_table:
                guests_by_table[a.table_id].append(member_lookup[a.member_id])

    tables_payload = []
    for idx, t in enumerate(event.tables):
        short_label = t.label if len(t.label) <= 6 else f"T{idx + 1:02d}"
        tables_payload.append(
            {
                "id": t.id,
                "label": t.label,
                "shortLabel": short_label,
                "seats": t.seats,
                "tags": list(t.tags),
                "guests": guests_by_table.get(t.id, []),
            }
        )

    title_esc = html.escape(event.name)
    stats_text = (
        html.escape(plan.stats.notes)
        if plan is not None
        else "No CP-SAT plan generated yet for this event."
    )
    status_badge = html.escape(f"v{plan.version} · {plan.stats.status}") if plan else "No plan"
    tables_json = json.dumps(tables_payload)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title_esc} — Seating Chart</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #faf7f2; color: #1c1917; margin: 0; padding: 24px; }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    .header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; background: #fff; border: 1px solid #e7e5e4; border-radius: 16px; padding: 16px 20px; margin-bottom: 20px; }}
    .title {{ font-size: 20px; font-weight: 700; margin: 0; }}
    .sub {{ font-size: 13px; color: #57534e; margin: 4px 0 0; }}
    .badge {{ display: inline-block; background: #d1fae5; color: #065f46; font-size: 12px; font-weight: 600; padding: 4px 10px; border-radius: 999px; }}
    .search {{ padding: 8px 12px; border: 1px solid #d6d3d1; border-radius: 10px; font-size: 14px; width: 260px; }}
    .layout {{ display: grid; grid-template-columns: 1.4fr 1fr; gap: 20px; }}
    @media (max-width: 860px) {{ .layout {{ grid-template-columns: 1fr; }} }}
    .floor {{ background: #fff; border: 1px solid #e7e5e4; border-radius: 20px; padding: 24px; }}
    .stage {{ display: inline-block; background: #781931; color: #fff; font-size: 12px; font-weight: 700; letter-spacing: 0.06em; padding: 6px 20px; border-radius: 999px; }}
    .center {{ text-align: center; }}
    .mid {{ display: flex; align-items: center; justify-content: center; gap: 12px; margin: 24px 0; }}
    .side {{ font-size: 10px; font-weight: 700; color: #fff; padding: 5px 8px; border-radius: 6px; letter-spacing: 0.05em; }}
    .buffet {{ background: #d97706; }}
    .stepfree {{ background: #1d4ed8; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(60px, 1fr)); gap: 12px; flex: 1; max-width: 480px; }}
    .node {{ width: 58px; height: 58px; border-radius: 999px; border: 2px solid #292524; color: #fff; display: flex; flex-direction: column; align-items: center; justify-content: center; cursor: pointer; margin: 0 auto; transition: transform .15s; }}
    .node:hover {{ transform: scale(1.06); }}
    .node.warm {{ background: #d97706; }}
    .node.acc {{ background: #1d4ed8; }}
    .node.std {{ background: #166534; }}
    .node.selected {{ background: #be123c; box-shadow: 0 0 0 4px #fecdd3; transform: scale(1.08); }}
    .node.match {{ background: #059669; box-shadow: 0 0 0 4px #a7f3d0; }}
    .n-lbl {{ font-size: 11px; font-weight: 700; line-height: 1.1; }}
    .n-cnt {{ font-size: 10px; opacity: 0.95; }}
    .footer {{ display: flex; justify-content: space-between; align-items: center; border-top: 1px solid #e7e5e4; padding-top: 12px; font-size: 11px; color: #57534e; }}
    .exit {{ background: #166534; color: #fff; font-size: 10px; font-weight: 700; padding: 3px 8px; border-radius: 6px; }}
    .panel {{ background: #fff; border: 1px solid #e7e5e4; border-radius: 20px; padding: 20px; }}
    .guest {{ display: flex; justify-content: space-between; align-items: center; border: 1px solid #e7e5e4; border-radius: 10px; padding: 8px 12px; margin-top: 8px; font-size: 13px; }}
    .tag {{ font-size: 10px; font-weight: 600; padding: 2px 7px; border-radius: 999px; margin-left: 4px; }}
    .tag-wc {{ background: #e0f2fe; color: #075985; }}
    .tag-unc {{ background: #fef3c7; color: #92400e; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="header">
      <div>
        <h1 class="title">{title_esc} <span class="badge">{status_badge}</span></h1>
        <p class="sub">{stats_text}</p>
      </div>
      <input id="search" class="search" type="search" placeholder="Search guest, family, or table…" />
    </div>
    <div class="layout">
      <div class="floor">
        <div class="center"><span class="stage">MANDAP / STAGE</span></div>
        <div class="mid">
          <span class="side buffet">BUFFET</span>
          <div id="grid" class="grid"></div>
          <span class="side stepfree">STEP-FREE</span>
        </div>
        <div class="footer">
          <span class="exit">EXIT</span>
          <span>Amber: Warm · Blue: Accessible · Green: Standard · Rose: Selected</span>
          <span class="exit">EXIT</span>
        </div>
      </div>
      <div class="panel">
        <h2 id="t-title" style="margin:0;font-size:17px;">Select a table</h2>
        <p id="t-sub" style="margin:4px 0 12px;font-size:12px;color:#57534e;"></p>
        <div id="t-guests"></div>
      </div>
    </div>
  </div>
  <script>
    const TABLES = {tables_json};
    let selectedId = TABLES[0] ? TABLES[0].id : null;
    let selectedMemberId = null;
    let query = '';
    const grid = document.getElementById('grid');
    const search = document.getElementById('search');
    const tTitle = document.getElementById('t-title');
    const tSub = document.getElementById('t-sub');
    const tGuests = document.getElementById('t-guests');

    function inferRelation(name, fam) {{
      const ln = name.toLowerCase();
      if (ln.includes('(bride)')) return 'Bride';
      if (ln.includes('(groom)')) return 'Groom';
      if (ln.includes('bride mom')) return "Bride's Mother";
      if (ln.includes('bride dad')) return "Bride's Father";
      if (ln.includes('groom mom')) return "Groom's Mother";
      if (ln.includes('groom dad')) return "Groom's Father";
      if (fam.toLowerCase().startsWith('bride')) return "Bride's Side (" + fam + ")";
      if (fam.toLowerCase().startsWith('groom')) return "Groom's Side (" + fam + ")";
      return 'Wedding Guest (' + fam + ')';
    }}

    function isMatch(t) {{
      if (!query) return false;
      if (t.label.toLowerCase().includes(query)) return true;
      return t.guests.some(g => g.name.toLowerCase().includes(query) || g.family.toLowerCase().includes(query));
    }}

    function inferPeerRel(selfG, peerG) {{
      if (selfG.family === peerG.family) {{
        const p = peerG.name.toLowerCase();
        if (p.includes('mom') || p.includes('dad')) return 'Immediate family (Parent)';
        if (p.includes('dadi') || p.includes('nana')) return 'Elder / Grandparent';
        return 'Same family';
      }}
      const sA = selfG.family.toLowerCase().startsWith('bride') ? 'bride' : (selfG.family.toLowerCase().startsWith('groom') ? 'groom' : null);
      const sB = peerG.family.toLowerCase().startsWith('bride') ? 'bride' : (peerG.family.toLowerCase().startsWith('groom') ? 'groom' : null);
      if (sA && sB) return sA === sB ? ('Same side (' + (sA === 'bride' ? "Bride's" : "Groom's") + ')') : 'Bride & Groom sides';
      return 'Other family (' + peerG.family + ')';
    }}

    function render() {{
      grid.innerHTML = '';
      TABLES.forEach(t => {{
        const btn = document.createElement('button');
        const cls = t.id === selectedId ? 'selected' : isMatch(t) ? 'match' : (t.tags.includes('warm') ? 'warm' : (t.tags.includes('accessible') ? 'acc' : 'std'));
        btn.className = 'node ' + cls;
        btn.title = t.label + ' (' + t.guests.length + '/' + t.seats + ')';
        btn.innerHTML = '<span class="n-lbl">' + t.shortLabel + '</span><span class="n-cnt">' + t.guests.length + '/' + t.seats + '</span>';
        btn.onclick = () => {{ selectedId = t.id; render(); }};
        grid.appendChild(btn);
      }});

      const active = TABLES.find(t => t.id === selectedId) || TABLES[0];
      if (!active) return;
      tTitle.textContent = active.label;
      tSub.textContent = active.guests.length + ' of ' + active.seats + ' seats filled';
      const allGuests = TABLES.flatMap(t => t.guests);
      tGuests.innerHTML = active.guests.length === 0
        ? '<p style="font-size:13px;color:#78716c;">No guests assigned to this table.</p>'
        : active.guests.map(g => {{
            const famPeers = active.guests.filter(p => p.family === g.family && p.id !== g.id);
            const otherPeers = active.guests.length - 1 - famPeers.length;
            const reasons = [];
            if (g.wheelchair) reasons.push(active.tags.includes('accessible') ? 'Wheelchair -> Accessible table' : 'Wheelchair');
            if (g.age >= 60) reasons.push(active.tags.includes('warm') ? 'Senior (60+) -> Warm table' : 'Senior (60+)');
            if (famPeers.length > 0) reasons.push('Grouped with ' + famPeers.length + ' from ' + g.family);
            if (reasons.length === 0) reasons.push('Optimal CP-SAT capacity fit');
            const rel = famPeers.length > 0
              ? 'Shares table with ' + famPeers.length + ' family member(s)' + (otherPeers > 0 ? ' & ' + otherPeers + ' other(s)' : '')
              : (otherPeers > 0 ? 'Shares table with ' + otherPeers + ' guest(s) from other families' : 'Seated alone');

            let inlineProfile = '';
            if (g.id === selectedMemberId) {{
              const famMembers = allGuests.filter(p => p.family === g.family);
              const tablemates = active.guests.filter(p => p.id !== g.id);
              inlineProfile =
                '<div style="margin-top:6px;border:1px solid #fecdd3;background:#fff1f2;border-radius:10px;padding:8px 10px;font-size:11px;">' +
                  '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">' +
                    '<strong>Mini Profile</strong>' +
                    '<button onclick="selectedMemberId=null;render();" style="border:none;background:none;cursor:pointer;font-weight:700;">×</button>' +
                  '</div>' +
                  '<div><strong>Bride/Groom:</strong> ' + inferRelation(g.name, g.family) + '</div>' +
                  '<div><strong>Family (' + famMembers.length + '):</strong> ' + famMembers.slice(0, 5).map(m => m.name).join(', ') + (famMembers.length > 5 ? ' +' + (famMembers.length - 5) + ' more' : '') + '</div>' +
                  '<div><strong>Relationships at ' + active.label + ' (' + tablemates.length + '):</strong>' +
                    (tablemates.length
                      ? '<div style="margin-top:4px;max-height:96px;overflow-y:auto;display:flex;flex-direction:column;gap:3px;">' +
                          tablemates.map(m =>
                            '<div style="display:flex;justify-content:space-between;background:#fff;padding:2px 6px;border-radius:6px;font-size:10px;">' +
                              '<span>' + m.name + '</span>' +
                              '<span style="color:#781931;font-weight:600;">' + inferPeerRel(g, m) + '</span>' +
                            '</div>'
                          ).join('') +
                        '</div>'
                      : ' Seated alone') +
                  '</div>' +
                  '<div style="margin-top:4px;color:#57534e;">RSVP: ' + (g.uncertain ? 'Uncertain' : 'Confirmed') + (g.wheelchair ? ' · Wheelchair' : '') + (g.age >= 60 ? ' · Senior (60+)' : '') + '</div>' +
                '</div>';
            }}

            return '<div class="guest" style="flex-direction:column;align-items:stretch;gap:4px;">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;">' +
                '<div><button onclick="selectedMemberId=selectedMemberId===\\'' + g.id + '\\'?null:\\'' + g.id + '\\';render();" style="border:none;background:none;padding:0;font-weight:700;cursor:pointer;text-align:left;color:#1c1917;">' + g.name + '</button><div style="font-size:11px;color:#78716c;">' + g.family + ' · Age ' + g.age + '</div></div>' +
                '<div>' + (g.wheelchair ? '<span class="tag tag-wc">Wheelchair</span>' : '') + (g.uncertain ? '<span class="tag tag-unc">Uncertain</span>' : '') + '</div>' +
              '</div>' +
              '<div style="font-size:11px;color:#57534e;">' + rel + '</div>' +
              '<div style="font-size:11px;font-weight:600;color:#781931;">Why here: ' + reasons.join(' · ') + '</div>' +
              inlineProfile +
            '</div>';
          }}).join('');
    }}

    search.addEventListener('input', e => {{
      query = (e.target.value || '').trim().toLowerCase();
      if (query) {{
        const first = TABLES.find(isMatch);
        if (first) selectedId = first.id;
      }}
      render();
    }});
    render();
  </script>
</body>
</html>"""


@router.get("/chart", response_class=HTMLResponse)
def get_latest_chart(request: Request) -> HTMLResponse:
    """Render the latest CP-SAT seating chart."""
    event, plan = _resolve_event_and_plan(request, None)
    return HTMLResponse(_render_chart_html(event, plan))


@router.get("/chart/{event_id}", response_class=HTMLResponse)
def get_event_chart(event_id: str, request: Request) -> HTMLResponse:
    """Render the CP-SAT seating chart for a specific event."""
    event, plan = _resolve_event_and_plan(request, event_id)
    return HTMLResponse(_render_chart_html(event, plan))
