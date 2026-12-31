# RoutePulse backend

FastAPI serves the configured campus network, validates schedules and runs CP-SAT or greedy planning, simulation, evaluation and event-driven breakdown recovery.

From the repository root, create the environment and start the API in PowerShell with Python 3.11 or 3.12 on your path.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

If `backend/.venv` is already installed, use the last command from `backend/`. Check [health](http://127.0.0.1:8000/health), [Swagger UI](http://127.0.0.1:8000/docs) and the [OpenAPI schema](http://127.0.0.1:8000/openapi.json).

## Data and history

The service reads `ROUTEPULSE_DATA_DIR` when set, otherwise it looks for the root `data/` directory and falls back to `backend/data/`. Keep the two copies in sync. Set environment variables in the process that starts Uvicorn.

The default local SQLite database is `backend/routepulse.sqlite3`. Set `ROUTEPULSE_HISTORY_PATH` to a writable file in an existing directory to separate experiments. The service retains the latest 30 evaluations and 100 runs. Vercel storage is temporary.

## Verification

Run these commands from `backend/` in a full checkout. The dataset test also reads the frontend's saved geometry.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_campus_data.py
.\.venv\Scripts\python.exe -m pytest -q
```

See [integration](../docs/INTEGRATION.md) for request examples, [planning and validation](../docs/OPITMIZATION_AND_VALIDATION.md) for feasibility rules and [scenarios](../docs/SCENARIOS.md) for sample results.
