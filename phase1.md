# Shaadi Seating Solver — Phase 1

> Replaces `PLAN.md`. Living document: change it via PR. Task checklists live in `tasks-backend.md` and `tasks-frontend.md`, not here.

## 1. Phases at a glance

| Phase | Scope |
|---|---|
| **1 (this doc)** | Accounts, event dashboard, 3-step event workspace: **Step 1** setup (tables, warm/accessible marking, optional blueprint) · **Step 2** guest list (manual or CSV) · **Step 3** readiness summary + a "Generate plan" button that does not generate yet. Everything editable and saved. |
| 2 | Plan generation (allocation model, solver, validation, plan view, stale handling, regenerate). |
| 3 | AI layer, plan sharing, hall recommendations. |

**Phase 1 must be built so Phases 2 and 3 slot in without rewrites.** See §6 (design rules).

## 2. Product context

Seat ~400 guests at a winter wedding: grandparents away from the draught, wheelchair space, feuding relatives apart, and the warm tables going to those who need them most. Organisers are families and wedding planners. Our differentiators (delivered in Phase 2): comfort-aware seating, held seats for uncertain guests, minimal-disruption re-planning.

Hackathon context: AWS winter hackathon; AWS services are mandatory for a prize; free tier wherever possible. We have time, so quality over speed.

## 3. User flow (Phase 1)

1. **Landing** → *Sign in / Register* (Cognito managed login).
2. **Dashboard** `/events` — list of the user's events. Initially empty ("No events yet — create your first event"). Create / rename / delete.
3. **Event workspace** `/events/:id` with a 3-step stepper. Steps can be visited in any order and re-edited at any time. Each step has an explicit **Save**.
   - **Step 1 — Setup** `/events/:id/setup`
     - Expected number of guests (optional, informational).
     - Number of tables and default seats per table. Changing the table count adds or removes table rows (removing asks for confirmation).
     - Table list: label (editable), seats (editable per table), tags per table: **Warm table (away from draught)** and **Wheelchair accessible**. Bulk actions: set seats for all, mark selected as warm.
     - Optional **blueprint** image upload (png/jpg/webp, ≤ 5 MB) with preview and remove.
     - *Should-have:* place numbered table markers on the blueprint (click to drop, drag to move); markers coloured by tag.
   - **Step 2 — Guests** `/events/:id/guests`
     - *Manual:* "Add family" (name) → "Add member" (name, age, **Uncertain** checkbox, **Wheelchair** checkbox). Edit/delete anything. Live totals: total, confirmed, uncertain.
     - *CSV:* download template → upload or paste → preview with row-level errors → choose **Append** or **Replace** → apply → Save.
   - **Step 3 — Plan** `/events/:id/plan`
     - **Readiness summary** (counts, capacity, issues — see §8.5).
     - **Generate plan** button → calls the API, which answers "not available yet"; the UI shows a neutral notice: *"Plan generation arrives in the next phase."* No error styling.
     - A **stale-plan banner** component exists (shows when `plan.stale`), unused until Phase 2.

**Out of scope for Phase 1 (do not build):** plan generation, solver, validator, plan view, dynamic changes, AI/Bedrock, sharing links, hall recommendations, comfort/heat-source model, keep-apart UI, PDF blueprints, demo-data button, organisation/team accounts.

## 4. Stack (approved)

| Layer | Choice |
|---|---|
| Frontend | React 18 + Vite + TypeScript + Tailwind; React Router; TanStack Query; types generated from `contracts/openapi.yaml` (`openapi-typescript`, `openapi-fetch`); Vitest + React Testing Library; MSW for mocking |
| Auth (UI) | Cognito **managed login** via OIDC authorization-code + PKCE (`react-oidc-context` / `oidc-client-ts` — confirm against current AWS Cognito docs when implementing) |
| Frontend hosting | S3 + CloudFront (SPA fallback to `index.html`) |
| Backend | **Python 3.12**, FastAPI, Pydantic v2, boto3, PyJWT, pytest (+ moto), ruff |
| Runtime | AWS Lambda **container image** + AWS Lambda Web Adapter, exposed via **Lambda Function URL** |
| Auth (API) | Amazon Cognito user pool (Essentials/Lite tier); backend verifies JWTs itself |
| Data | DynamoDB (single table, on-demand) |
| Files | S3 private bucket for blueprints (presigned POST/GET) |
| IaC | AWS SAM |
| Ops | CloudWatch, an AWS Budget alarm |

Cognito's free tier is 10,000 monthly active users on Lite/Essentials, and the default email sender is capped (about 50/day) — fine for development and a video; switch to SES before real users.

## 5. Repository layout and working agreement

```
/
├── phase1.md
├── tasks-backend.md
├── tasks-frontend.md
├── README.md                (backend person)
├── contracts/               (shared)
│   ├── openapi.yaml
│   ├── errors.md
│   ├── csv-format.md
│   └── examples/            event.json, guests.json, readiness.json, solver-input.example.json …
├── backend/                 (backend person)
├── frontend/                (frontend person)
├── infra/                   (backend person)  SAM template(s)
├── scripts/                 (backend person)
├── data/                    (backend person)  sample CSV (dev/testing only)
└── docs/{backend,frontend}/
```

There is **no CODEOWNERS file**; ownership is by agreement:
- Each person edits only their own directories. The shared surface is `contracts/` (plus `README.md`/`.gitignore`, owned by the backend person).
- **No shared lockfiles.** Frontend: `package.json`/lockfile. Backend: `requirements*.txt`.
- **Contract changes:** one PR touching only `contracts/`, reviewed by both. After M0 they are **additive only** (new optional fields). Never rename or remove a field without discussing it.
- **Mock first.** Frontend develops against MSW using `contracts/examples/`. Backend develops against pytest + in-memory repository + dev auth. Neither waits for the other until M2.
- **Tick checkboxes only in your own task file.** That removes the most common source of merge conflicts.

### Branching and merging
You plan to merge at the end. That works because the directories are disjoint, but integration surprises (auth, CORS, type mismatches) are cheaper to find early. So:
1. **M0:** merge `contracts/` and the repo scaffold into `main` first. Everyone branches from that.
2. Work on your own branch(es). **At the end of each milestone, merge `main` into your branch** (or merge your branch to `main` if you prefer); at M2 and M4 do a **trial merge** of both branches together and run the full flow.
3. Final merge: squash or merge-commit into `main`, then deploy from `main`.
4. Commit prefixes: `be:`, `fe:`, `infra:`, `contract:`, `docs:`.

## 6. Design rules (non-negotiable: they keep Phases 2–3 cheap)

1. **Stable IDs.** Families, members, tables and events have opaque IDs (`f_…`, `m_…`, `t_…`, `e_…`). Never identify anything by list position. IDs are never reassigned. The client generates IDs for new items (format `^[a-z]{1,3}_[A-Za-z0-9]{6,32}$`); the server validates format and uniqueness.
2. **Event `revision`.** An integer on the event, incremented on every successful save that changes the *solver-relevant inputs* (setup PUT or guests PUT). Saves require `If-Match: <revision>`; a mismatch returns 409 `revision_conflict`. A future plan stores `basedOnRevision`; `stale = plan.basedOnRevision != event.revision`.
3. **Plans are separate records**, versioned, never embedded in the event. In Phase 1 the plan endpoints exist but return "unavailable".
4. **`PlanGenerator` interface** in the backend (`generate(problem) -> plan`). Phase 1 ships `NotAvailableGenerator`. Phase 2 adds the real one without touching routes.
5. **Problem builder now.** `domain/problem_builder.py` converts a stored event into the solver input JSON (§8.6), with tests and a debug-only route. This gives the allocation-model teammate the real input shape from day one.
6. **Tags, not booleans.** Tables carry `tags: ["warm","accessible"]`. Future attributes (computed comfort, heat sources) are additional optional fields.
7. **Layout is its own sub-object** of the event (tables + blueprint), so Phase 3 hall recommendations can reuse layouts.
8. **Thin handlers over a domain service layer.** Routers parse/validate and call services (`add_family`, `replace_guests`, `save_setup`, `compute_readiness` …). Later event-day changes and the AI layer call the same services.
9. **One central ownership check:** `get_event_for_user(user, event_id)`. Non-owners get 404. Phase 3 share links become separate token records.
10. **Repository interface** (`EventRepository`) with an in-memory implementation (tests, local dev) and a DynamoDB implementation. The same contract tests run against both.
11. **Explicit saves; no silent autosave** in Phase 1 (an unsaved-changes guard warns on navigation).

## 7. Domain model (JSON, camelCase) — draft v1, freeze at M0

```jsonc
// Event (API response)
{
  "id": "e_9f2c1a7b",
  "name": "Sharma–Verma Wedding",
  "date": "2027-01-24",                // optional, ISO date
  "revision": 7,
  "createdAt": "2026-12-20T10:00:00Z",
  "updatedAt": "2026-12-21T08:15:00Z",
  "settings": { "expectedGuests": 400, "defaultSeatsPerTable": 10 },
  "tables": [
    { "id": "t_a1b2c3", "label": "Table 1", "seats": 10,
      "tags": ["warm"],                // allowed: "warm", "accessible"
      "position": { "x": 0.31, "y": 0.22 } }   // optional; normalised 0..1 over the blueprint image
  ],
  "blueprint": { "key": "blueprints/e_9f2c1a7b/3f9a.png", "filename": "hall.png", "contentType": "image/png" },  // or null
  "families": [
    { "id": "f_d4e5f6", "name": "Sharma family",
      "members": [
        { "id": "m_g7h8i9", "name": "Ramesh Sharma", "age": 72, "uncertain": true, "wheelchair": false }
      ] }
  ],
  "constraints": [
    { "id": "c_j1k2l3", "type": "keep_apart", "memberIds": ["m_g7h8i9", "m_x1y2z3"] }   // stored, no UI in Phase 1
  ]
}
```

**Limits (validated server-side; the UI mirrors them):** events per user 25 · tables per event 300 · seats per table 1–30 · members per event 1,000 · members per family 30 · names ≤ 80 chars · age 0–120 · blueprint ≤ 5 MB, png/jpeg/webp · CSV ≤ 1 MB.

**Constants (config, not hard-coded):** `SENIOR_AGE = 60`, `LOW_BUFFER_PCT = 5`.

## 8. Backend behaviour

### 8.1 API (`/api/v1`, JSON)
All endpoints except `/health` require `Authorization: Bearer <access token>`.

| Method & path | Purpose |
|---|---|
| `GET /health` | liveness (no auth) |
| `GET /events` | list summaries `{id,name,date,updatedAt,memberCount,tableCount}` |
| `POST /events` `{name,date?}` | create empty event (defaults: `defaultSeatsPerTable=10`, no tables) |
| `GET /events/{id}` | full event |
| `PATCH /events/{id}` `{name?,date?}` | rename/date; does **not** bump `revision` |
| `DELETE /events/{id}` | delete event (and blueprint) |
| `PUT /events/{id}/setup` `{settings,tables[]}` + `If-Match` | save Step 1; bumps `revision`; returns event |
| `PUT /events/{id}/guests` `{families[],constraints[]}` + `If-Match` | save Step 2; bumps `revision`; returns event |
| `POST /events/{id}/guests/import-preview` `{csv}` | parse CSV; returns `{families[],errors[],warnings[]}`; saves nothing |
| `POST /events/{id}/blueprint/upload` `{filename,contentType,sizeBytes}` | returns presigned POST `{url,fields,key}` |
| `PUT /events/{id}/blueprint` `{key,filename,contentType}` | attach an uploaded file (key must match the event's prefix) |
| `GET /events/{id}/blueprint` | returns `{url}` (short-lived signed GET) or 404 |
| `DELETE /events/{id}/blueprint` | detach and delete the file |
| `GET /events/{id}/readiness` | readiness summary (§8.5) |
| `POST /events/{id}/plans` | Phase 1: **501** `plan_generation_unavailable` |
| `GET /events/{id}/plans/latest` | Phase 1: `{ "plan": null }` |
| `GET /events/{id}/debug/problem` | solver input JSON; only when `DEBUG_ROUTES=true` |

Blueprint attach/remove does **not** bump `revision`. Table `position` changes (inside the setup PUT) do.

### 8.2 Errors
`{ "error": { "code": "…", "message": "…", "details": {} } }`. Codes: `unauthorized` (401), `not_found` (404), `validation_error` (422), `revision_conflict` (409, `details.currentRevision`), `payload_too_large` (413), `limit_exceeded` (409), `plan_generation_unavailable` (501). Document in `contracts/errors.md`.

### 8.3 Data model (DynamoDB single table)

| PK | SK | Content |
|---|---|---|
| `USER#<sub>` | `EVENT#<id>` | summary (name, date, counts, updatedAt, revision) for the dashboard |
| `EVENT#<id>` | `INPUTS` | ownerId, name, date, createdAt, updatedAt, revision, settings, tables, blueprint, families, constraints |
| `EVENT#<id>` | `PLAN#<version>` | *(Phase 2)* plan records |

Saving writes the `INPUTS` item (conditioned on `revision`) and the summary item in one `TransactWriteItems`. No GSI in Phase 1. The inputs item must stay well under DynamoDB's 400 KB item limit — hence the 1,000-member cap.

### 8.4 Auth
- Cognito user pool, one app client (no secret, authorization-code + PKCE), managed-login domain. Callback/logout URLs: CloudFront URL and `http://localhost:5173`.
- API verifies the **access token**: signature via the pool's JWKS (cached across warm invocations), `iss`, `token_use == "access"`, `client_id`, `exp`. User ID = `sub`.
- **Dev auth mode** (`AUTH_MODE=dev`, header `X-Dev-User: <id>`) exists for local runs and tests. The app **must refuse to start** if `AUTH_MODE=dev` while `ENV != local`. The SAM template never sets it.
- Function URL auth type is `NONE`; security is the JWT check + reserved concurrency + budget alarm.

### 8.5 Readiness (`GET /events/{id}/readiness`)
```jsonc
{ "revision": 7,
  "counts":   { "families": 120, "members": 412, "confirmed": 389, "uncertain": 23, "seniors": 58, "wheelchair": 3 },
  "capacity": { "tables": 45, "seats": 450, "warmTables": 8, "warmSeats": 80, "accessibleTables": 4, "accessibleSeats": 40 },
  "issues":   [ { "severity": "warning", "code": "no_warm_tables", "message": "…" } ],
  "ready": true }
```
Uncertain members **hold a seat**, so `members` (not `confirmed`) must fit in `seats`.

| Code | Severity | Condition |
|---|---|---|
| `no_tables` | error | no tables |
| `no_guests` | error | no members |
| `over_capacity` | error | members > seats |
| `expected_guests_mismatch` | warning | `expectedGuests` set and ≠ members |
| `no_accessible_tables` | warning | wheelchair members > 0 and no accessible table |
| `no_warm_tables` | warning | seniors > 0 and no warm table |
| `few_warm_seats` | info | seniors > warmSeats |
| `low_buffer` | info | free seats < `LOW_BUFFER_PCT`% of seats |

`ready = no errors`. Messages are human-readable; the frontend renders `message` verbatim.

### 8.6 Problem builder (Phase 2 hand-off)
`build_problem(event) -> dict`, used by `/debug/problem` and later by the solver:
```jsonc
{ "families": [ /* as in the event */ ],
  "constraints": [ /* as in the event */ ],
  "tables": [ { "id": "t_a1b2c3", "seats": 10, "tags": ["warm"], "position": {"x": 0.31, "y": 0.22} } ],
  "settings": { "seniorAge": 60 },
  "params": { "timeLimitSec": 15, "seed": 42 } }
```
Phase 2 solver output (draft): `{ "assignments": [{ "memberId", "tableId", "tentative" }], "unseated": [], "stats": { "status", "objective", "solveMs", "notes" } }`.

### 8.7 CSV format (`contracts/csv-format.md`)
Header required, case-insensitive, UTF-8 (BOM tolerated): `family,name,age,uncertain,wheelchair`.
- `uncertain`, `wheelchair`: `yes/no/true/false/y/n/1/0`, blank = no. `wheelchair` column optional.
- Rows with the same `family` (trimmed, case-insensitive) form one family. Blank `family` → a single-person family named after the member.
- Errors (row number + reason): missing name, non-integer or out-of-range age, unknown boolean value, exceeding limits. Warnings: duplicate name + age within a family.
- The server only parses; the client merges (**Append**/**Replace**) into its local state and saves with `PUT /guests`.

## 9. Frontend behaviour

- Env vars: `VITE_API_BASE_URL`, `VITE_AUTH_MODE` (`cognito`|`mock`), `VITE_COGNITO_AUTHORITY`, `VITE_COGNITO_CLIENT_ID`, `VITE_COGNITO_DOMAIN`.
- API client generated from `contracts/openapi.yaml`; every request attaches the access token; 401 → redirect to sign-in; 409 `revision_conflict` → dialog ("This event changed elsewhere. Reload?").
- Event workspace holds a **local draft** per step and a Save bar (Save / Discard). Navigating with unsaved changes prompts.
- Performance: 400 guests (≈120 families) must stay smooth — collapse families by default; virtualise if needed.
- Copy: tag labels exactly "Warm table (away from draught)" and "Wheelchair accessible" (keeps the winter story in the product).
- Accessibility basics: labels on all inputs, keyboard-operable steps/dialogs, sufficient contrast, responsive down to tablet width (phone is a Could).
- Mock mode: MSW handlers backed by `contracts/examples/`, with fake auth, so the frontend runs with no backend.

## 10. Backend project layout (suggested)

```
backend/
  app/
    main.py              app factory, middleware, error handlers
    config.py
    api/                 health, events, setup, guests, blueprint, readiness, plans, debug
    auth/                jwt verification, dev auth, current_user dependency
    domain/              models.py, services/ (events, setup, guests, csv_import, readiness, problem_builder)
    plans/               PlanGenerator protocol, NotAvailableGenerator
    repo/                base.py (Protocol), memory.py, dynamodb.py
    storage/             blueprint storage (S3 + local fake)
  tests/
  Dockerfile  requirements.txt  requirements-dev.txt  README.md
```

## 11. Milestones

| # | Milestone | Exit criteria |
|---|---|---|
| **M0** | Contract freeze (both) | `contracts/` merged to `main`: openapi, errors, csv-format, examples. Repo scaffold. |
| **M1** | Skeletons | Backend: deployed `/health`; Cognito pool + JWT verification; dev auth locally. Frontend: app shell, MSW mocks, generated types; sign-in works against Cognito. |
| **M2** | Core flow on real API | Dashboard + event CRUD + Step 1 saved/reloaded from DynamoDB; guests endpoint + CSV parser done. **Trial merge #1.** |
| **M3** | Step 2 + blueprint + readiness | Manual and CSV guest entry end-to-end; blueprint upload; readiness endpoint. Frontend hosted on CloudFront. |
| **M4** | Step 3 + stubs | Step 3 UI, plan stubs, problem-builder debug route, optional blueprint placement. **Trial merge #2**, full manual run-through. |
| **M5** | Harden + ship | Error/empty/loading states, tests, README, final deploy from `main`, handover notes for Phase 2. |

## 12. Definition of done (Phase 1)

A new user can: register and sign in → see an empty dashboard → create an event → set tables (count, seats, warm, accessible) and optionally upload a blueprint → enter guests manually and via CSV (a 400-guest CSV imports in a couple of seconds) → edit any of it and save → see an accurate readiness summary → click **Generate plan** and see the "not available yet" notice. Data persists across sessions and devices. Two browser tabs editing the same event produce a clean conflict message, not silent data loss. Deployed on AWS; no secrets in the repo; dev auth impossible in the deployed environment.

## 13. Security and privacy

- Central ownership check; non-owners get 404.
- Strict CORS (CloudFront domain + localhost). S3 bucket private; presigned URLs are short-lived; blueprint keys must match `blueprints/<eventId>/…`.
- Function URL is public: reserved concurrency, input size limits, budget alarm.
- Guest names and ages are personal data: do not use real people's data in tests, screenshots or the demo video; log IDs, not names.
- No secrets in git (`.env*` ignored; `.env.example` committed).

## 14. Risks

| Risk | Mitigation |
|---|---|
| Auth setup eats time | Use managed login; build dev auth + mock mode first so nobody is blocked. |
| Contract drift | Single `openapi.yaml`; generated types; additive-only after M0. |
| Late integration surprises (CORS, tokens) | Trial merges at M2 and M4; frontend switches from mocks to the real API at M2. |
| Container/Lambda friction | Do BE-2 early; `sam build` needs Docker. |
| Scope creep | Re-read §3 "Out of scope" before adding anything. |
| Phase 2 solver needs a different input | Problem builder is the single seam; the model teammate reviews §8.6 at M0. |

## 15. Decisions assumed (change via PR)

- Table-level assignment (Phase 2), member-level output.
- Uncertain members hold a seat; readiness counts them.
- "Good table" = tag `warm`; plus tag `accessible`. No computed comfort in Phase 1.
- Senior threshold is 60; blueprint images only (no PDF).
- Explicit Save per step; revision-based conflict handling.
- Generate plan shows a neutral "not available yet" notice.
- Keep-apart and wheelchair data are stored; only the wheelchair checkbox has UI in Phase 1.

## 16. Working with Claude + Antigravity

For each task: paste `phase1.md`, your task file, the task ID, and the current files in `contracts/` into Claude and ask for the Antigravity prompt for that task. Antigravity must be told to inspect the repo first, follow existing conventions, make minimal focused changes, add tests, and report what changed. Finish each task with tests passing, a small PR, and the checkbox ticked in your own task file.
