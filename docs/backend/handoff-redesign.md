# Backend Redesign Handoff (`shaadi-dev`)

## Runtime & Environment Variables
- **Python runtime:** Python 3.11+ (uses `enum.StrEnum` in `backend/app/domain/models.py`).
- **Required in deployed environments (`ENV=prod`):**
  - `ENV=prod`
  - `AUTH_MODE=cognito`
  - `TABLE_NAME` — DynamoDB single-table name
  - `BLUEPRINTS_BUCKET` — Private S3 bucket for hall blueprints and guest CSV storage
  - `COGNITO_ISSUER`, `COGNITO_CLIENT_ID` — Cognito JWT verification
  - `GUEST_TOKEN_SECRET` — NoEcho SAM parameter (`GuestTokenSecret`) used to sign `X-Guest-Token` HMAC-SHA256 tokens
- **Solver & tuning variables (`infra/template.yaml`):**
  - `SOLVER_TIME_LIMIT_SEC=15`
  - `SOLVER_WORKERS=1`
  - `DEBUG_ROUTES=false`
- **Local dev mode (`ENV=local`, `AUTH_MODE=dev`):**
  - Uses `InMemoryEventRepository` seeded by `seed_redesign_demo_event` and `seed_sample_event_4` when `TABLE_NAME` is unset.

## Deploying to `shaadi-dev`
1. Ensure Docker, AWS CLI, and SAM CLI are configured for the target AWS account (`ap-south-1`).
2. Run:
   ```bash
   ./scripts/deploy_backend.sh
   ```
   Pass `GuestTokenSecret` and ensure the Amplify frontend origin is included in `AllowedOrigins` and `X-Guest-Token` is in Function URL CORS `AllowHeaders`.
3. Verify the live stack:
   ```bash
   python scripts/smoke_api.py \
     --api-base-url <FunctionUrl> \
     --domain <CognitoDomain> \
     --client-id <UserPoolClientId> \
     --redesign-guest-flow
   ```

## Known Limits
- Max **1,000** guests per event (`MAX_GUESTS_PER_EVENT`), **200** clusters (`MAX_CLUSTERS_PER_EVENT`), **1 MB** CSV import.
- Name length: **1–80** characters; guest note length: **200** characters.
- Wrong PIN lockout: **5** failed attempts trigger a **15-minute** `pin_locked` cooldown.
- Legacy `POST /public/events/{id}/rsvp` and `PUT /events/{id}/guests` remain temporarily for backwards compatibility until Member 2's solver routes are merged and verified end-to-end.
