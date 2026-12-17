# Shaadi Seating Solver

A Phase 1 web app for seating roughly 400 wedding guests. The backend is FastAPI on AWS Lambda and the frontend is React + TypeScript.

## Source of truth

- [phase1.md](phase1.md) defines the product, domain, design rules, backend behaviour and CSV format.
- [tasks-backend.md](tasks-backend.md) and [tasks-frontend.md](tasks-frontend.md) contain the team task checklists.

## Repository layout

- `backend/` — backend owner
- `frontend/` — frontend owner
- `infra/` — backend owner
- `scripts/` — contract validation and backend tooling
- `data/` — backend-owned development data
- `docs/backend/` and `docs/frontend/` — owner-specific notes
- `contracts/` — shared API contract and examples

## Working agreement

Ownership is by agreement: edit only your own directory unless a shared contract change is reviewed by both developers. Contract changes are made through a PR touching only `contracts/`; after M0 they are additive-only. No shared lockfiles or CODEOWNERS file.

## Validate the contract

Use a throwaway virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r scripts\requirements.txt
.venv\Scripts\python scripts\validate_contracts.py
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
sam build --template-file infra\template.yaml
sam deploy --stack-name shaadi-dev --region ap-south-1 --capabilities CAPABILITY_IAM --resolve-s3 --resolve-image-repos
```

### Teardown

Note: `BlueprintsBucket` must be emptied before running `sam delete` (CloudFormation cannot delete a non-empty S3 bucket).

```powershell
sam delete --stack-name shaadi-dev --region ap-south-1 --no-prompts
```
