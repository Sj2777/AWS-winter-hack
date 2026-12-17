# Backend & Infra Tasks — Phase 1

Owner of: `backend/`, `infra/`, `scripts/`, `data/`, `README.md`, `.gitignore`. Co-owner of `contracts/`.
Read `phase1.md` first (especially §6 design rules, §7 domain, §8 backend behaviour). Do not edit `frontend/`.

**How to use:** for each task, give Claude `phase1.md` + this file + the task ID + the current `contracts/` files, and ask for the Antigravity prompt. Tick the box here when merged. Sizes: **S** (hours) · **M** (about a day) · **L** (multi-day).

---

## M0 — Contract freeze (with the frontend person)

- [ ] **BE-0 · Contracts (M)**
  - Write `contracts/openapi.yaml` from `phase1.md` §7–§8: all endpoints, request/response schemas, error envelope, `If-Match` header, security scheme (bearer).
  - Write `contracts/errors.md`, `contracts/csv-format.md`.
  - Write `contracts/examples/`: `event.json` (empty event), `event-full.json` (~10 families, 6 tables, blueprint), `readiness.json`, `import-preview.json`, `solver-input.example.json`.
  - Acceptance: both of you have reviewed; `openapi-typescript` generates types without errors; examples validate against the schemas. Merged to `main`.

## M1 — Skeleton

- [x] **BE-1 · Backend scaffold (M)**
  - `backend/` per `phase1.md` §10: FastAPI app factory, config from env, error-envelope handlers, `/health`, Pydantic domain models matching the contract, in-memory repository, dev auth (`X-Dev-User`), ruff, pytest, `requirements*.txt`, README with run/test commands.
  - The app refuses to start if `AUTH_MODE=dev` and `ENV != local`.
  - Acceptance: `uvicorn` runs locally with no AWS credentials; `pytest` passes; `/health` returns 200.

- [x] **BE-2 · AWS hygiene + SAM v1 + first deploy (M)**
  - Account hygiene: MFA on the root user, an IAM user/role for deploys (not root), an **AWS Budget** alarm, one region chosen and recorded in README.
  - `Dockerfile` (Lambda container + AWS Lambda Web Adapter), `infra/template.yaml`: DynamoDB table (PK/SK strings, on-demand), Lambda from the image, **Function URL** (auth `NONE`, CORS for localhost and a placeholder for CloudFront), **reserved concurrency**, memory/timeouts sensible for CRUD. `scripts/deploy_backend.sh`.
  - Acceptance: `GET <function-url>/api/v1/health` returns 200 from AWS. Stack deletes cleanly.

- [x] **BE-3 · Cognito + JWT verification (M)**
  - In SAM: user pool (Essentials, email sign-in), app client (no secret, auth-code + PKCE), managed-login domain, callback/logout URLs for localhost and CloudFront (parameterised). Stack outputs: pool ID, client ID, domain, issuer URL.
  - Backend auth dependency: verify the access token (signature via cached JWKS, `iss`, `token_use=access`, `client_id`, `exp`). Unit tests with a locally generated key pair and mocked JWKS (expired, wrong issuer, wrong client, tampered).
  - Share the outputs with the frontend person (they go into `frontend/.env.local`).
  - Acceptance: a token from the real pool is accepted; invalid tokens get 401 in the error envelope.

## M2 — Core flow

- [x] **BE-4 · DynamoDB repository (M)**
  - `EventRepository` interface (create, get, list-by-user, save inputs with revision check, delete) with in-memory and DynamoDB implementations. Single-table layout from `phase1.md` §8.3; saves use `TransactWriteItems` (INPUTS conditioned on revision + summary item).
  - One shared contract-test suite runs against both implementations (use moto or DynamoDB Local for the DynamoDB one).
  - Acceptance: tests pass for both; a stale revision write fails cleanly.

- [x] **BE-5 · Events CRUD + dashboard list + ownership (M)**
  - `GET/POST /events`, `GET/PATCH/DELETE /events/{id}`; central `get_event_for_user` (non-owner → 404); enforce 25 events/user; summaries stay in sync.
  - Acceptance: user A cannot read, modify or delete user B's event (tested); limits tested.

- [x] **BE-6 · Step 1 endpoint — setup (M)**
  - `PUT /events/{id}/setup` with `If-Match`; validation (tables ≤ 300, seats 1–30, tags ∈ {warm, accessible}, unique valid IDs, positions in 0..1, settings ranges); bumps `revision`; updates the summary item.
  - Acceptance: missing/stale `If-Match` → 428/409 with `currentRevision`; invalid payloads → 422 with field details.

- [x] **BE-7 · Step 2 endpoint — guests (M)**
  - `PUT /events/{id}/guests` with `If-Match`; validation (members ≤ 1,000, family ≤ 30, age 0–120, name length, unique IDs, `constraints` reference existing members); bumps `revision`.
  - Acceptance: 1,000-member payload saves under the item-size limit; oversize → `limit_exceeded`.

- [x] **BE-8 · CSV import preview (M)**
  - `POST /events/{id}/guests/import-preview` per `phase1.md` §8.7: BOM, quoted fields, CRLF, case-insensitive headers, boolean variants, blank family, row-level errors with row numbers, duplicate warnings, size/limit checks. Returns families with freshly generated IDs; saves nothing.
  - Acceptance: parametrised pytest suite covering the edge cases above; a 400-row CSV parses in well under a second.

- [x] **BE-16 · Sample data (S)** *(dev/testing only — not exposed in the UI)*
  - `tools/gen_sample_csv.py` → `data/sample_guests_400.csv` (~120 families, ~400 members, a spread of ages, some uncertain, a few wheelchair users, fictional names) and a small CSV with deliberate errors for testing.
  - Share with the frontend person for testing and with the allocation-model teammate later.

## M3 — Step 2 completion, blueprint, readiness, hosting

- [x] **BE-9 · Blueprint storage (M)**
  - SAM: private S3 bucket (CORS for browser POST from localhost/CloudFront, block public access). Endpoints: presigned **POST** with `content-length-range` ≤ 5 MB and image content types; attach (key must match `blueprints/<eventId>/`); signed GET (short-lived); delete (removes the object). Local fake storage for dev/tests.
  - Acceptance: a browser upload succeeds; an oversize or non-image upload is rejected by S3; a foreign key is rejected by the API.

- [x] **BE-10 · Readiness (S–M)**
  - `compute_readiness(event)` and `GET /events/{id}/readiness` per `phase1.md` §8.5 (counts, capacity, issues table, `ready`). Constants from config.
  - Acceptance: unit tests for every issue code and for the boundary cases (members = seats, buffer threshold).

- [ ] **BE-13 · Frontend hosting (M)**
  - SAM: S3 bucket + CloudFront (origin access control, SPA fallback: 403/404 → `/index.html`), outputs for the site URL. `scripts/deploy_frontend.sh` (build, sync, invalidate). Wire the CloudFront URL into Cognito callback URLs and Function URL CORS.
  - Acceptance: deployed frontend loads on a deep link (refresh on `/events/abc/setup` works).

## M4 — Plan stubs and Phase 2 seam

- [x] **BE-11 · Plan stubs + PlanGenerator (S)**
  - Plan record model (id, eventId, version, basedOnRevision, status, assignments, stats). `PlanGenerator` protocol + `NotAvailableGenerator`. `POST /plans` → 501 `plan_generation_unavailable`; `GET /plans/latest` → `{plan:null}`; `stale` computed from `basedOnRevision`.
  - Acceptance: tests; OpenAPI matches.

- [ ] **BE-12 · Problem builder + debug route (M)**
  - `build_problem(event)` per `phase1.md` §8.6; `GET /events/{id}/debug/problem` only when `DEBUG_ROUTES=true` (off in deployed stacks). Update `contracts/examples/solver-input.example.json` to match.
  - Acceptance: tests; the allocation-model teammate has reviewed the shape.

- [ ] **BE-15 · OR-Tools smoke test (S, optional)**
  - Add `ortools` to a branch of the container, run a trivial CP-SAT model inside Lambda, record image size and cold-start time. Do **not** merge into `main` unless the teammate is ready.
  - Purpose: de-risk Phase 2.

## M5 — Harden and ship

- [ ] **BE-14 · Hardening (M)**
  - Consistent error envelope everywhere; structured JSON logging (IDs, no guest names); CloudWatch log retention; request size limits; verify dev auth is impossible in the deployed stack; `README` with local run, deploy and teardown; `docs/backend/` notes on the data model and Phase 2 hand-off.
  - Acceptance: fresh-clone setup works from the README; final deploy from `main` passes a manual run-through.

---

## Integration checkpoints (with the frontend person)
- **After BE-3:** send them the Cognito outputs and the Function URL.
- **M2 trial merge:** run the whole flow against the real API.
- **M4 trial merge:** full manual run-through, including a revision conflict from two tabs.
