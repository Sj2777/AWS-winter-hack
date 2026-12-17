# Frontend Guide — Shaadi Seating Solver

## Tech Stack
- **React 18 + TypeScript + Vite + Tailwind CSS**
- **Routing:** React Router (`createBrowserRouter`) with `useBlocker` for unsaved-changes guards
- **Server state:** TanStack Query (`@tanstack/react-query`)
- **API client:** `openapi-fetch` typed from `src/api/schema.d.ts` (generated from `contracts/openapi.yaml` via `npm run gen:api`)
- **Auth:** `react-oidc-context` / `oidc-client-ts` for AWS Cognito (Authorization Code + PKCE), plus offline `mock` mode
- **Mocking & Tests:** MSW (`msw/browser` and `msw/node`) backed by `contracts/examples/`, Vitest + React Testing Library

## Environment Variables
Copy `frontend/.env.example` to `frontend/.env.local` (ignored by git):

| Variable | Description |
|---|---|
| `VITE_API_BASE_URL` | Backend base URL including `/api/v1` (e.g. `http://localhost:8000/api/v1` or Lambda Function URL) |
| `VITE_AUTH_MODE` | `mock` (offline MSW + fake user) or `cognito` (real Cognito OIDC) |
| `VITE_COGNITO_AUTHORITY` | Cognito issuer URL (`https://cognito-idp.<region>.amazonaws.com/<poolId>`) |
| `VITE_COGNITO_CLIENT_ID` | Cognito app client ID |
| `VITE_COGNITO_DOMAIN` | Cognito managed login domain (`https://<domain>.auth.<region>.amazoncognito.com`) |

## Project Structure
- `src/api/` — `schema.d.ts` (OpenAPI generated types) and `client.ts` (`openapi-fetch` client, `ApiError`, presigned S3 upload)
- `src/auth/` — `AuthProvider.tsx` (mock + Cognito OIDC wrapper) and `RequireAuth.tsx`
- `src/components/`
  - `layout/AppLayout.tsx` — Top bar, email display, sign in/out
  - `setup/BlueprintSection.tsx` — Presigned S3 upload, preview, removal, and interactive normalized `0..1` table placement
  - `guests/FamilyCard.tsx` & `CsvImportTab.tsx` — Collapsible family cards, client-side IDs, CSV template/preview/append/replace
  - `plan/StalePlanBanner.tsx` — Phase 2 seam driven by `plan.stale`
  - `ui/` — `Modal.tsx` (focus-trapped dialog), `ToastProvider.tsx`, `ErrorBoundary.tsx`
- `src/hooks/useStepDraft.ts` — Shared local-draft / dirty-state hook used by Steps 1 and 2
- `src/mocks/` — `db.ts` (seeded from `contracts/examples/`), `handlers.ts` (every API endpoint), `csvParser.ts`, `browser.ts`, `server.ts`
- `src/pages/` — `LandingPage.tsx`, `AuthCallbackPage.tsx`, `DashboardPage.tsx`, and `workspace/` (`EventWorkspaceLayout.tsx`, `SetupPage.tsx`, `GuestsPage.tsx`, `PlanPage.tsx`)
- `src/utils/` — `ids.ts`, `csv.ts`, `readiness.ts`

## Common Commands
Run from `frontend/`:

```powershell
npm run dev          # Start Vite dev server (uses MSW when VITE_AUTH_MODE=mock)
npm run gen:api      # Regenerate src/api/schema.d.ts from ../contracts/openapi.yaml
npm run lint         # Run ESLint
npm run typecheck    # Run tsc --noEmit
npm test             # Run Vitest + RTL test suite against MSW
npm run build        # Typecheck + production Vite bundle in dist/
```

## Switching to the Real Backend & Cognito
1. Set `VITE_AUTH_MODE=cognito` in `frontend/.env.local`.
2. Fill `VITE_API_BASE_URL`, `VITE_COGNITO_AUTHORITY`, `VITE_COGNITO_CLIENT_ID`, and `VITE_COGNITO_DOMAIN` using the backend SAM stack outputs.
3. Ensure the Cognito app client has `<origin>/auth/callback` in callback URLs and `<origin>` in sign-out URLs.
