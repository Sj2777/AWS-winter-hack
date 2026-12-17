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
