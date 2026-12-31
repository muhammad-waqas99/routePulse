# RoutePulse

[![Live Demo](https://img.shields.io/badge/Live-Demo-brightgreen?style=for-the-badge&logo=vercel)](https://routepulse-frontend.vercel.app/)

**Campus Transportation Planning & Optimization** \
Plan campus shuttle service, test disruptions and compare passenger outcomes with operating costs.

[![Wild Bugs 2026 Hackathon](https://img.shields.io/badge/Wild_Bugs-2026_Hackathon-0F766E?style=for-the-badge)](https://github.com/muhammad-waqas99/routePulse)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white&style=for-the-badge)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white&style=for-the-badge)](https://fastapi.tiangolo.com/)
[![OR-Tools](https://img.shields.io/badge/OR--Tools-CP--SAT-0F766E?style=for-the-badge)](https://developers.google.com/optimization/cp/cp_solver)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=20232A&style=for-the-badge)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-6-3178C6?logo=typescript&logoColor=white&style=for-the-badge)](https://www.typescriptlang.org/)
[![Vite](https://img.shields.io/badge/Vite-Build_Tool-646CFF?logo=vite&logoColor=white&style=for-the-badge)](https://vite.dev/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-Styling-06B6D4?logo=tailwindcss&logoColor=white&style=for-the-badge)](https://tailwindcss.com/)
[![Lucide React](https://img.shields.io/badge/Lucide_React-Icons-F56565?logo=lucide&logoColor=white&style=for-the-badge)](https://lucide.dev/)
[![Recharts](https://img.shields.io/badge/Recharts-Charts-22B5BF?style=for-the-badge)](https://recharts.org/)
[![Axios](https://img.shields.io/badge/Axios-HTTP_Client-5A29E4?logo=axios&logoColor=white&style=for-the-badge)](https://axios-http.com/)
[![Leaflet](https://img.shields.io/badge/Leaflet-Maps-199900?logo=leaflet&logoColor=white&style=for-the-badge)](https://leafletjs.com/)

## Overview

RoutePulse is a campus shuttle planning and operations platform developed as a team project for the **Wild Bugs 2026 Hackathon**.

RoutePulse compares a published timetable with a proposed schedule under the same demand, vehicle availability and road conditions. It reports how many riders reach their destinations, how long riders wait and what each plan costs. The included service data is synthetic.

Start with the [problem and solution](docs/PROBLEM_STATEMENT_AND_SOLUTION.md), [architecture](docs/architecture.md) or [API integration guide](docs/INTEGRATION.md).

## Features

### Operations Dashboard

- Filter the map by route and select a stop to see daily demand, routes served and the next scheduled arrival.
- Read the same whole-minute arrival in the popup and stop panel. The display marks arrivals that roll into the next service day.
- Inspect buses grouped at their configured starting stops, vehicle capacities and the buses scheduled on each route.
- Review demand charts, unavailable vehicles and estimated capacity issues on the normal timetable.

### Recovery Planner

- Open **Simulation Scenarios**, select one of ten scenarios and choose **Run Optimization**.
- Compare completed journeys, passenger coverage, skipped trips, operating cost and timetable changes.
- Inspect the original and proposed service on the map. Review validation findings when a plan cannot run.
- Use the [breakdown recovery API](docs/INTEGRATION.md#7-breakdown-recovery) for a new failure after a schedule has been accepted.

### Performance Lab

- Select a scenario and a dated saved run or choose **Run analysis** to create a new evaluation.
- Compare waiting time, unserved passengers, fleet utilization, capacity findings, distance and cost.
- Switch between **Original**, **Compare** and **Updated**. Dashed gray lines show original service and solid blue lines show proposed service. Filter by bus or route to inspect reassignments.
- Compare planned trips with simulated starts, boardings and peak onboard loads. Open scenario details, stop activity, trip schedules and run activity without moving the charts below.
- Read the saved scenario settings. The dashboard flags older evaluations that use current settings for display.

### Planning and Simulation

- Schedule departures and assign buses with OR-Tools CP-SAT, then validate the plan independently.
- Set a full-timetable operating budget and limit additional trips through the API.
- Rank extra departures by unmet demand, connect earlier or later trips within route headway limits and retry undersized vehicle assignments.
- Allow bounded intermediate stop holds in limited service and position buses in advance for possible replacements.
- Simulate boarding, waiting deadlines, travel between trips, closures and breakdowns. Save each evaluation with its effective scenario settings.

## Technology Stack

| Category | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Styling | Tailwind CSS |
| API Client | Axios |
| Data Visualization | Recharts |
| Maps | Leaflet, React Leaflet |
| Icons | Lucide React |
| Backend | Python, FastAPI, Uvicorn |
| Optimization | OR-Tools CP-SAT |
| Data Validation | Pydantic |
| Evaluation history | SQLite |
| Testing | pytest, HTTPX, Node.js test runner |

## Architecture

```mermaid
flowchart TD
    A[React dashboard] --> B[FastAPI]
    B --> C[Network, scenarios and demand]
    C --> D[Baseline timetable]
    C --> E[CP-SAT or greedy planning]
    D --> F[Baseline simulation]
    E --> G{Candidate valid?}
    G -- Yes --> H[Candidate simulation]
    G -- No --> I[Validation findings]
    F --> J[Evaluation]
    H --> J
    I --> J
    J --> K[(SQLite history)]
    J --> A
    B --> L[Breakdown recovery API]
    L --> M[Future service validation]
```

The frontend handles dashboard presentation, user interaction, maps, and charts. The FastAPI backend manages network data, scenario processing, plan generation, validation, simulation, and evaluation.

For detailed module organization and API contracts, see [architecture](docs/architecture.md).

## How It Works

1. **Load the network.** Inspect the original timetable, fleet and stop demand in Operations.
2. **Select a scenario.** Both plans receive the same disruption, demand, seed and evaluation window.
3. **Simulate the baseline.** Unavailable buses leave unassigned trips. The simulator records what service can actually run.
4. **Generate a candidate.** The planner can adjust departures, change buses and schedule relief trips within the configured limits.
5. **Validate the plan.** Only a verified candidate receives comparison metrics. The baseline can have violations.
6. **Compare results.** Check additional riders served alongside changes in cost, distance and waiting time.

## Dataset

RoutePulse includes a configured campus transportation dataset for repeatable scenario analysis.

| Data entity | Records |
| --- | --- |
| Stops | 40 |
| Routes | 10 |
| Vehicles | 25 |
| Scheduled trips | 200 |
| Passenger demand groups | 900 |
| Passengers on a normal day | 4,003 |
| Planning scenarios | 10 |

| Conditions | Scenario IDs |
| --- | --- |
| Regular or restricted service | `normal`, `limited_service` |
| Higher demand | `demand_surge`, `event_peak` |
| Road disruption | `traffic_delay`, `road_closure` |
| Fleet disruption | `vehicle_failure`, `fleet_shortage`, `mid_trip_breakdown` |
| Multiple disruptions | `combined_disruption` |

The network uses OpenStreetMap stops around Georgia Tech in Atlanta and saved OSRM road geometry. Schedules, demand, bus status and GPS samples are synthetic. The maps show planned service and sample positions. See [geography metadata](data/network/geography_metadata.json) for sources and attribution.

### Example evaluation

In a [local simulation](docs/SCENARIOS.md#reference-results) of `normal`, the original timetable served 2,911 of 4,003 riders. The candidate served 3,769, with 23 extra trips and 12.0% higher operating cost. Average wait among riders who boarded fell from 12.68 to 10.33 minutes. Solver choices can vary.

See [scenario configuration](docs/SCENARIOS.md) for all ten inputs and [planning and validation](docs/OPITMIZATION_AND_VALIDATION.md) for the scoring rules and limits.

## Repository Structure

```text
routepulse/
├── api/                    # Root-level deployment entrypoint
├── backend/
│   ├── api/                # Backend deployment entrypoint
│   ├── app/
│   │   ├── api/            # FastAPI routes and dependencies
│   │   ├── evaluation/     # Baseline and candidate comparison
│   │   ├── optimizer/      # Vehicle assignment and planning
│   │   ├── prediction/     # Demand, ETA, and risk utilities
│   │   ├── schemas/        # Pydantic data models
│   │   ├── simulation/     # Transportation simulation
│   │   └── validation/     # Plan constraint validation
│   ├── data/               # Dataset copy for backend-only deployments
│   ├── scripts/            # Dataset utilities
│   ├── tests/              # Backend tests
│   └── pyproject.toml
├── data/
│   ├── network/            # Campus network data
│   ├── scenarios/          # Scenario definitions
│   └── *.json              # Demand and simulation fixtures
├── frontend/
│   ├── src/
│   │   ├── api/            # API clients and adapters
│   │   ├── components/     # Dashboard, maps, and charts
│   │   ├── data/           # Saved road geometry
│   │   ├── hooks/          # Data and request state
│   │   ├── lib/            # Utility functions
│   │   ├── pages/          # Application pages
│   │   └── types/          # TypeScript types
│   └── package.json
├── docs/
└── README.md
```

## Getting Started

### Prerequisites

- Python 3.11 or 3.12 recommended with the pinned OR-Tools package
- Node.js 24 with npm for the frontend and TypeScript tests
- Git

### 1. Clone the repository

```bash
git clone --branch fix/routepulse-planning-integrity https://github.com/muhammad-waqas99/routePulse.git
cd routePulse
```

### 2. Start the backend

In PowerShell, start from the repository root with Python available as `python`. If the project environment and dependencies are already installed, run only `cd backend` and the Uvicorn command.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Check [API health](http://127.0.0.1:8000/health) and open the [interactive API reference](http://127.0.0.1:8000/docs). The [backend README](backend/README.md) covers dataset selection and testing.

### 3. Start the frontend

Open a second PowerShell terminal at the repository root.

```powershell
cd frontend
npm ci
npm run dev
```

Open [RoutePulse](http://localhost:5173). The default API origin is `http://localhost:8000`. To change it, copy `frontend/.env.example` to `frontend/.env.local`, set `VITE_API_BASE_URL` and restart Vite. See the [frontend README](frontend/README.md).

### 4. Docker alternative

From the repository root, run `docker compose up --build` with Docker Compose v2. The frontend and API use localhost ports 5173 and 8000. Stop any native servers on those ports first. Compose mounts the root dataset read-only and uses a named volume for evaluation history.

## API Reference

The backend exposes REST endpoints for network data, scenarios, optimization, validation, simulation, and performance evaluation.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Check API health |
| `GET` | `/api/v1/network` | Retrieve campus network data |
| `GET` | `/api/v1/scenarios` | List disruption scenarios |
| `POST` | `/api/v1/recover` | Reassign future service after a breakdown |
| `POST` | `/api/v1/optimize` | Generate and validate a candidate plan |
| `POST` | `/api/v1/validate` | Validate a submitted plan |
| `POST` | `/api/v1/evaluate` | Compare baseline and candidate performance |
| `POST` | `/api/v1/scenarios/{scenario_id}/run` | Run a scenario simulation |
| `GET` | `/api/v1/operations/overview` | Retrieve dashboard data |
| `GET` | `/api/v1/evaluations` | List evaluation summaries |
| `GET` | `/api/v1/evaluations/{evaluation_id}` | Retrieve evaluation details |
| `GET` | `/api/v1/runs/{run_id}` | Retrieve simulation run details |

For request schemas and response formats, visit `/docs` while the backend is running.

## Configuration

| Variable | Used by | Purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Frontend | Base URL of the backend API |
| `ROUTEPULSE_CORS_ORIGINS` | Backend | Comma-separated frontend origins permitted by the API |
| `FRONTEND_URL` | Backend | Fallback when `ROUTEPULSE_CORS_ORIGINS` is unset or empty |
| `ROUTEPULSE_DATA_DIR` | Backend | Optional path to the dataset |
| `ROUTEPULSE_HISTORY_PATH` | Backend | Optional writable SQLite file path |

For deployment, configure the frontend's API URL to point to the deployed backend and configure the backend's CORS origins to include the frontend's exact production origin.

Redeploy the relevant service after changing its environment variables.

## Development

Run the following checks from the repository root after installing both projects.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
cd ../frontend
node --test tests/*.test.mjs
npm run lint
npm run build
```

The backend tests include cross-checks against the root dataset and the frontend's saved route geometry. Run them from a complete checkout.

## Hackathon Context

RoutePulse was developed as a team project for the **Wild Bugs 2026 Hackathon**, with a focus on campus transportation planning, operational constraints, disruption recovery, and performance analysis.

---

Built with React, TypeScript, Python, and FastAPI.
