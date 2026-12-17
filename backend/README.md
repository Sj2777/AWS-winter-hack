# Shaadi Seating Solver — Backend

FastAPI + Pydantic v2 backend for the Shaadi Seating Solver (Phase 1). Target runtime is Python 3.12.

## Setup

### Windows (PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp .env.example .env
```

## Run locally

No AWS credentials are required for local development.

### Windows (PowerShell)

```powershell
cd backend
$env:ENV = "local"
$env:AUTH_MODE = "dev"
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

### macOS / Linux

```bash
cd backend
ENV=local AUTH_MODE=dev .venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

Verify liveness:

- `GET http://localhost:8000/api/v1/health` → `{"status":"ok"}`

## Test & Lint

### Windows (PowerShell)

```powershell
cd backend
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m pytest
```

### macOS / Linux

```bash
cd backend
.venv/bin/python -m ruff check .
.venv/bin/python -m ruff format --check .
.venv/bin/python -m pytest
```
