# Shaadi Seating Optimization System

A production-grade Indian Wedding (Shaadi) seating optimization engine built with **Google OR-Tools CP-SAT**, **Pydantic v2**, and **FastAPI**.

## Features
- **Hierarchical Two-Stage CP-SAT Solver:** Scales to 450+ guests by solving global table assignments (Stage 1) followed by seat-level polishing (Stage 2).
- **Hard Constraints:** Table capacities, locked VIP/family seats, Bride/Groom/VIP/Ladies/Gents table exclusivity, infants/toddlers seated adjacent to their mother/guardian, wheelchair/walker accessibility, `do_not_sit_together` physical distance separation, and a 3.5m spatial safety buffer (including behind-the-chair seats) for `is_womanizer_risk` guests.
- **Soft Preferences:** Joint-family clustering, couples together or separate, cousin/friend groups, language/community affinity, elder quiet/restroom zones, alcohol vs. conservative elder separation, and hierarchy respect.
- **Dynamic Re-Optimization:** Warm-starts (`AddHint`), frozen guest subsets (`fixed_guest_ids`), and UNSAT conflict diagnostics (`AddAssumptions`) for late RSVPs and `+1`s.
- **Interactive Web UI & Exports:** Zoomable seat-level floorplan (`/chart`), standalone `.html` chart export, and Excel (`.xlsx`) exports.

## Quick Start
```bash
python3.13 -m venv .venv
.venv/bin/pip install ortools pydantic fastapi uvicorn pandas openpyxl pytest
.venv/bin/pytest -v
PYTHONPATH=src .venv/bin/uvicorn shaadi_seating.web:app --host 127.0.0.1 --port 8088
```

## Documentation
- [Architecture & Mathematical Formulation](docs/ARCHITECTURE_AND_FORMULATION.md)
- [Workflow Architecture & Use Cases](docs/WORKFLOW_AND_USE_CASES.md)
