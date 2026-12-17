# Frontend Tasks — Phase 1

Owner of: `frontend/`. Co-owner of `contracts/`.
Read `phase1.md` first (especially §3 user flow, §6 design rules, §9 frontend behaviour). Do not edit `backend/`, `infra/`, `scripts/` or `data/`.

**How to use:** for each task, give Claude `phase1.md` + this file + the task ID + the current `contracts/` files, and ask for the Antigravity prompt. Tick the box here when merged. Sizes: **S** (hours) · **M** (about a day) · **L** (multi-day).

Until the backend is deployed (M1–M2), work entirely against **MSW mocks** and `VITE_AUTH_MODE=mock`. Switch to the real API at the M2 trial merge.

---

## M0 — Contract freeze (with the backend person)

- [ ] **FE-0 · Review contracts (S)**
  - Review `contracts/openapi.yaml` and examples against `phase1.md` §3 and §9. Check that every screen has the data it needs (e.g. dashboard summaries, readiness messages).
  - Run `openapi-typescript` locally and confirm the generated types look sensible.
  - Acceptance: your comments are resolved before the contract is merged to `main`.

## M1 — Skeleton

- [ ] **FE-1 · Scaffold (M)**
  - `frontend/`: Vite + React 18 + TS + Tailwind, React Router, TanStack Query, ESLint/Prettier, Vitest + React Testing Library. Script to generate API types from `../contracts/openapi.yaml`; thin typed API client (`openapi-fetch`) with token attachment and the error-envelope handling (401 → sign-in, 409 `revision_conflict`, others → toast).
  - MSW handlers for **every endpoint** backed by `contracts/examples/` (mutable in-memory state so saves persist during a session); `VITE_AUTH_MODE=mock` gives a fake signed-in user. `.env.example` with all variables from `phase1.md` §9.
  - App shell: top bar, routes for landing, `/events`, `/events/:id/{setup,guests,plan}` (placeholders).
  - Acceptance: `npm run dev` runs fully offline against mocks; `npm test` and `npm run build` pass.

- [ ] **FE-2 · Auth UI (M)**
  - Cognito managed login via OIDC code + PKCE (`react-oidc-context`/`oidc-client-ts`; confirm against current AWS docs). Sign in/register button, callback route, sign out, protected routes, token refresh, access token attached to every API call. Show the user's email in the top bar (from the ID token).
  - Mock mode keeps working.
  - Acceptance: against the real pool (values from the backend person): register, sign in, refresh the page and stay signed in, sign out; unauthenticated deep links redirect to sign-in and return afterwards.
  - *Depends on:* BE-3 outputs.

## M2 — Core flow

- [ ] **FE-3 · Dashboard (M)**
  - `/events`: list of event cards (name, date, guests, tables, last updated), **empty state** ("No events yet — create your first event"), create-event dialog (name, optional date), rename, delete with confirmation, loading and error states.
  - Acceptance: works against mocks and the real API; creating an event navigates to its Step 1.

- [ ] **FE-4 · Event workspace shell (M)**
  - `/events/:id` layout: event name header, 3-step stepper (Setup · Guests · Plan) with free navigation, **Save bar** (Save / Discard, dirty indicator), unsaved-changes guard on navigation and tab close, `revision` tracking and `If-Match` on saves, **409 conflict dialog** (reload / keep editing), toasts, error boundary, 404 view.
  - Provide a reusable "draft state per step" hook so Steps 1 and 2 share the same save/discard behaviour.
  - Acceptance: with two tabs open, saving in the second produces the conflict dialog in the first (test in the mock and at M2 on the real API).

- [ ] **FE-5 · Step 1 — Setup (L)**
  - Settings: expected guests (optional), number of tables, default seats per table. Changing the table count adds/removes rows (removing tables that have custom settings asks for confirmation).
  - Table list/grid: editable label and seats, tag toggles **"Warm table (away from draught)"** and **"Wheelchair accessible"**; bulk actions (set seats for all, mark selected as warm); inline validation mirroring server limits (tables ≤ 300, seats 1–30).
  - Acceptance: edit, save, reload the page → values persist; invalid input blocks Save with clear messages.

## M3 — Step 2, blueprint, hosting

- [ ] **FE-6 · Step 2 — Manual guest entry (L)**
  - Families as collapsible cards: "Add family" (name), "Add member" (name, age, **Uncertain** checkbox, **Wheelchair** checkbox), inline edit/delete for families and members (delete family confirms). Sticky totals bar: total / confirmed / uncertain. Search by family or member name. IDs generated client-side (`f_`, `m_` + random).
  - Performance: ~120 families / ~400 members stays smooth (collapsed by default; virtualise if needed).
  - Acceptance: add a family of four with one uncertain elder, save, reload; totals correct; 400-guest sample from `data/` stays responsive.

- [ ] **FE-7 · Step 2 — CSV import (M)**
  - Tab next to manual entry. "Download CSV template" link, file upload or paste, calls `import-preview`, shows a preview table plus **row-level errors/warnings** (blocking errors disable Apply), **Append / Replace** choice (Replace asks for confirmation), Apply merges into the local draft, then Save as usual.
  - Acceptance: the sample CSV from `data/` imports in a couple of seconds; the error-laden CSV shows clear row-numbered messages.
  - *Depends on:* BE-8 (mock it before then).

- [ ] **FE-8 · Blueprint upload (M)**
  - In Step 1: pick or drop a png/jpg/webp (≤ 5 MB, client-side checks), request the presigned POST, upload directly to S3 with progress, attach, show a preview; remove with confirmation. Friendly failures (too large, wrong type, upload failed).
  - Acceptance: works in mock mode (fake upload) and against the real bucket.
  - *Depends on:* BE-9.

## M4 — Step 3 and placement

- [ ] **FE-9 · Step 3 — Readiness + Generate plan (M)**
  - Readiness panel from `GET /readiness`: count cards, capacity bar (members vs seats), warm/accessible capacity, issues list grouped by severity with clear icons. Refetches after saves.
  - **Generate plan** button → `POST /plans`; on 501 `plan_generation_unavailable`, show a neutral info notice ("Plan generation arrives in the next phase"), not an error.
  - **StalePlanBanner** component driven by `plan.stale` from `GET /plans/latest` (renders nothing in Phase 1; covered by a unit test with a mocked stale plan).
  - Acceptance: issues update after editing Steps 1–2 and saving; no console errors.
  - *Depends on:* BE-10, BE-11 (mock first).

- [ ] **FE-10 · Blueprint table placement (L, Should-have)**
  - When a blueprint exists, show it with numbered table markers: click empty space to drop the next unplaced table, drag to move, delete a marker to unplace, markers coloured by tag (warm / accessible) with a legend. Positions are stored normalised 0–1 over the image and saved with Step 1. Works alongside the table list (the list is always available).
  - Acceptance: positions persist after reload and stay correct if the browser window is resized.
  - *Cut this first if time is short.*

## M5 — Polish and ship

- [ ] **FE-11 · Polish and UX (M)**
  - Empty/loading/error states everywhere, copy review (keep the winter wording), keyboard and screen-reader basics (labels, focus order, dialog focus trapping), contrast check, responsive down to tablet (phone as a Could), favicon/title.
  - Acceptance: a person outside the team can complete the full flow without help (test with one friend).

- [ ] **FE-12 · Tests and release (M)**
  - Tests for the key flows against MSW: create event → Step 1 save → manual guests → CSV import → readiness → generate-plan notice; conflict dialog; unsaved-changes guard. Production build check; deploy with the backend person's `scripts/deploy_frontend.sh`; `docs/frontend/` notes (structure, how to mock, env vars).
  - Acceptance: CI-style run (`lint`, `test`, `build`) passes from a fresh clone.

---

## Integration checkpoints (with the backend person)
- **After BE-3:** get the Cognito outputs and the Function URL; fill `.env.local`.
- **M2 trial merge:** switch `VITE_AUTH_MODE=cognito` and `VITE_API_BASE_URL` to the real API; run the whole flow.
- **M4 trial merge:** full manual run-through, including a revision conflict from two tabs.
