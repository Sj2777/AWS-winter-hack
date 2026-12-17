# Shaadi Seating Solver

A Phase 1 web app for seating roughly 400 wedding guests. The backend is FastAPI on AWS Lambda and the frontend is React + TypeScript.

## Source of truth

- [phase1.md](phase1.md) defines the product, domain, design rules, backend behaviour and CSV format.
- [tasks-backend.md](tasks-backend.md) and [tasks-frontend.md](tasks-frontend.md) contain the team task checklists.
- [docs/backend/data-model.md](docs/backend/data-model.md) and [docs/backend/phase2-handoff.md](docs/backend/phase2-handoff.md) document the DynamoDB schema, concurrency, and Phase 2 solver hand-off.

## Repository layout

- `backend/` — backend owner
- `frontend/` — frontend owner
- `infra/` — backend owner (SAM template)
- `scripts/` — contract validation, deployment, and live smoke checks
- `data/` — backend-owned development CSV fixtures
- `docs/backend/` and `docs/frontend/` — owner-specific notes
- `contracts/` — shared API contract and examples

## Working agreement

Ownership is by agreement: edit only your own directory unless a shared contract change is reviewed by both developers. Contract changes are made through a PR touching only `contracts/`; after M0 they are additive-only. No shared lockfiles or CODEOWNERS file.

## Fresh-clone local setup (Backend)

Requires **Python 3.12**. No AWS credentials are needed for local development.

### Windows (PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Run the local API server (`ENV=local`, `AUTH_MODE=dev`):

```powershell
$env:ENV = "local"
$env:AUTH_MODE = "dev"
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp .env.example .env
ENV=local AUTH_MODE=dev .venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

Verify health: `GET http://localhost:8000/api/v1/health` → `{"status":"ok"}`.

## Lint, test & contract validation

### Backend lint & pytest (from `backend/`)

```powershell
# Windows (PowerShell)
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest -v
```

```bash
# macOS / Linux
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m pytest -v
```

### Contract validation (from repo root)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r scripts\requirements.txt
.venv\Scripts\python scripts\validate_contracts.py
```

## Live API smoke test (`scripts/smoke_api.py`)

Runs the Cognito PKCE browser login and exercises health, auth (401), events CRUD, setup (If-Match/409/428), guests (including 400 guests), CSV import preview, blueprint S3 presigned POST/attach/get/delete, readiness, plans stubs, and cleanup against the deployed stack:

```powershell
backend\.venv\Scripts\python scripts\smoke_api.py `
  --api-url https://<function-url> `
  --cognito-domain https://<cognito-domain> `
  --client-id <user-pool-client-id>
```

## Backend deploy & teardown (AWS)

- **Region:** `ap-south-1`
- **Prerequisites:**
  - AWS CLI configured with a non-root IAM deploy user/role
  - AWS SAM CLI
  - Docker Desktop (running)
  - Git Bash (on Windows, to run `.sh` scripts)

### Deploy

Note: The account Lambda concurrency limit in `ap-south-1` is currently too low to reserve `10` concurrent executions (AWS requires at least 10 unreserved), so `ReservedConcurrency` defaults to `0` (omitted). Set it to `10` once the account concurrency limit is raised.

```bash
# Default stack: shaadi-dev in ap-south-1 (ReservedConcurrency=0)
./scripts/deploy_backend.sh

# Override stack name, region, and reserved concurrency
./scripts/deploy_backend.sh shaadi-dev ap-south-1 10
```

Or with SAM directly:

```powershell
sam validate --lint --template-file infra\template.yaml --region ap-south-1
sam build --template-file infra\template.yaml
sam deploy --stack-name shaadi-dev --region ap-south-1 --capabilities CAPABILITY_IAM --resolve-s3 --resolve-image-repos --parameter-overrides ReservedConcurrency=0
```

### Full teardown

CloudFormation cannot delete a non-empty S3 bucket, so empty `BlueprintsBucket` before running `sam delete`:

```powershell
$bucket = aws cloudformation describe-stacks --stack-name shaadi-dev --region ap-south-1 --query "Stacks[0].Outputs[?OutputKey=='BlueprintsBucketName'].OutputValue" --output text
aws s3 rm "s3://$bucket" --recursive --region ap-south-1
sam delete --stack-name shaadi-dev --region ap-south-1 --no-prompts
```
