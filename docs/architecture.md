# RoutePulse Architecture

This document describes the architecture of RoutePulse, including its frontend, backend services, data flow, API contracts, and deployment configuration.

For the project overview and setup instructions, see [README.md](../README.md). For vehicle assignment and constraint validation details, see [planning and validation](OPITMIZATION_AND_VALIDATION.md).

## 1. System Architecture

```mermaid
flowchart TB
    subgraph Frontend["Frontend — React and TypeScript"]
        App[AppLayout] --> Ops[Operations]
        App --> Planner[Simulation Scenarios]
        App --> Lab[Performance Lab]
        Ops --> Client[Axios]
        Planner --> Client
        Lab --> Client
        Shapes[(Saved road geometry)] --> Maps[Leaflet maps]
        Ops --> Maps
        Planner --> Maps
        Lab --> Maps
    end

    subgraph Backend["Backend — FastAPI"]
        API[API routers] --> Data[Network, scenario and demand loaders]
        API --> Overview[Operations overview]
        API --> Evaluation[Evaluation]
        API --> Recovery[Breakdown recovery]
        API --> Planning[CP-SAT or greedy planner]
        Evaluation --> Planning
        Planning --> Checks[Independent validator]
        Recovery --> Checks
        Evaluation --> Simulation[Discrete-event simulator]
        Recovery --> Simulation
        Simulation --> Checks
        Evaluation --> History[(SQLite history)]
        API --> History
    end

    Client <-->|HTTP and JSON| API
    Caller[External dispatch client] --> API
    Data --> Files[(Network, demand, scenarios and bus status)]
    Overview --> Checks
```

The dashboard presents schedules and simulation results. The backend makes planning decisions and checks constraints. A caller can submit an unexpected breakdown through the API. There is no automatic GPS subscription or dispatch process.

## 2. Frontend Architecture

### Application Structure

[main.tsx](../frontend/src/main.tsx) mounts `App`, which renders `AppLayout`. The layout switches between three pages using the IDs in [navigation.ts](../frontend/src/config/navigation.ts) and resets the main scroll container on a page change.

| Page | Component | Responsibilities |
|---|---|---|
| Operations | `OperationPage.tsx` | Overview, scheduled arrivals, grouped bus markers, stop demand, route assignments and alerts |
| Simulation Scenarios | `RecoveryPlanner.tsx` | Scenario selection, evaluation, passenger coverage, cost, feasibility and proposed schedule changes |
| Performance Lab | `PerformanceLab.tsx` | Saved comparisons, run activity, route layers, trip schedules, stop activity and fleet utilization |

### API Client and Data Adapters

The Axios client is defined in `frontend/src/api/client.ts`. API modules organize requests and transform backend responses into frontend view models.

| Module | Responsibility |
|---|---|
| `api/client.ts` | Shared HTTP client and API base URL |
| `api/operation.ts` | Read the operations overview, including rounded travel times and distances |
| `api/scenarios.ts` | Scenario retrieval and presentation |
| `api/optimization.ts` | Evaluation requests and optimization response mapping |
| `api/evaluation.ts` | Evaluation summaries and detailed results |

`useOperationsOverview` manages overview loading and retries. `useOptimization` manages the Simulation Scenarios request. Performance Lab loads summaries and scenarios together, then fetches the selected evaluation by ID. `AnalysisSelect` places menus outside the page layout. `AnalysisDetails` uses native dialogs with scrollable content to keep the underlying charts in place.

### Maps and Visualizations

React Leaflet displays service routes. Recharts displays demand and performance comparisons.

- `CampusMap.tsx` groups buses at starting stops. `arrivalEstimates.ts` uses the departure time and rounded segment minutes. `OperationPage.tsx` shares its computed arrivals between the popup and stop panel, with the route filter applied.
- `SimulationChangeMap.tsx` compares scheduled trip counts on the configured network. `PassengerCoverage.tsx` compares completed journeys and cost when metrics are available.
- `PerformanceRouteMap.tsx` and `RunMapCanvas.tsx` display original service in dashed gray and updated service in solid blue. The original layer appears briefly before the comparison, unless reduced motion is enabled. A user can choose **Original**, **Compare** or **Updated**.
- `routeComparison.ts` matches services by trip ID and retains the other assignment when a bus changes. It separates scheduled trips, simulated starts, boardings and peak onboard load.
- `MapPopup.tsx` positions popups above the markers and moves the map if needed to keep details visible.

[mapRoutes.ts](../frontend/src/lib/mapRoutes.ts) prefers saved shapes from `frontend/src/data/routeGeometry.json` when route endpoints match. For missing or unmatched geometry it can request OSRM driving directions using stop coordinates and fall back to connected stop points. Street tiles are external. The normal bundled routes use saved shapes.

Performance Lab draws closed links and estimates detours by distance over saved geometry. The backend uses travel time first and distance to break ties. Both plans face the same closure. A map line is an illustration of planned service and can differ from the modeled path. It does not trace a vehicle's GPS history.

## 3. Backend Architecture

The backend is implemented in Python using FastAPI and Pydantic.

The application entry point is `backend/app/main.py`. It creates the FastAPI application, configures CORS, and registers the API routers.

### Core Modules

| Module | Responsibility |
|---|---|
| `app/main.py` | Application initialization and router registration |
| `app/api/` | REST endpoints and request handling |
| `app/api/deps.py` | Load inputs, apply request limits and validate scenario references |
| `app/schemas/` | Network, scenario, planning options, plan, metrics and validation models |
| `app/mobility.py` | Bidirectional movement graph, empty travel and closure detours |
| `app/history.py` | SQLite persistence and retention for runs and evaluations |
| `app/optimizer/` | Candidate vehicle assignment and planning |
| `app/validation/` | Independent operational constraint validation |
| `app/simulation/` | Passenger and vehicle event simulation |
| `app/evaluation/` | Baseline-versus-candidate comparison |
| `app/prediction/` | Demand forecasting, ETA estimation, and risk utilities |

### Planning and Optimization

The API passes `solver="cp_sat"` by default to [solve.py](../backend/app/optimizer/solve.py). The greedy path is also available through `solver="greedy"`. The active modules below are relative to `backend/app/optimizer/`.

| Module | Role |
|---|---|
| `fallback.py`, `model.py` | Build the published baseline and construct vehicle assignments for a starting plan |
| `solve.py`, `scoring.py` | Estimate demand windows, rank optional services and score simulated schedules |
| `timing.py` | Search permitted departure minutes while respecting the order of buses and routes |
| `capacity_service.py`, `relief.py` | Try extra service near overloaded trips or bounded intermediate holds when enabled |
| `cp_sat.py` | Assign vehicles, link service extensions, enforce the operating budget and retry capacity shortfalls |
| `staging.py`, `recovery.py` | Record advance repositioning and reassign future trips after a reported failure |

The solver works on the configured routes. A closure replaces the travel time and distance of an affected segment with a detour over reachable links while preserving the boarding sequence. See [optimization and validation](OPITMIZATION_AND_VALIDATION.md) for search limits and scoring.

### Validation

[constraints.py](../backend/app/validation/constraints.py) checks assignment coverage, vehicles, availability, departure windows, headways, turnaround, repositioning, capacity, holds, staging, budget and optional transfers. Both hard violations and unverified constraints prevent full feasibility. The same segment rounding and movement graph are used by the planner, validator and simulator.

### Simulation and Evaluation

The simulation engine models passenger arrivals, boarding, vehicle movement, waiting deadlines, and breakdown events using configured inputs.

The simulator records completed journeys separately from boardings. Service distance and empty travel contribute to operating cost. [comparison.py](../backend/app/evaluation/comparison.py) reports candidate minus baseline for each compared metric and identifies whether higher or lower values are preferred.

SQLite keeps the latest 30 evaluations and 100 simulation runs. The default local database is `backend/routepulse.sqlite3`. Set `ROUTEPULSE_HISTORY_PATH` to a writable file for workers sharing one filesystem. Summary queries exclude event payloads. Each API run has a unique ID and a separate fingerprint of the simulation inputs.

Serverless instances use temporary storage. History can disappear after a cold start and is local to each instance. Use a backend with a persistent shared volume for durable history.

The prediction package contains demand, ETA and risk utilities. The registered dashboard endpoints use configured demand and timetable estimates. The API exposes no live prediction feed.

## 4. Repository Structure

```text
routepulse/
├── api/
│   └── index.py
├── backend/
│   ├── api/
│   │   └── index.py
│   ├── app/
│   │   ├── api/
│   │   ├── evaluation/
│   │   ├── optimizer/
│   │   ├── prediction/
│   │   ├── schemas/
│   │   ├── simulation/
│   │   ├── validation/
│   │   ├── history.py
│   │   ├── mobility.py
│   │   └── main.py
│   ├── scripts/
│   ├── tests/
│   ├── data/
│   └── pyproject.toml
├── data/
│   ├── network/
│   ├── scenarios/
│   ├── demand.json
│   ├── demand_history.json
│   ├── trip_history.json
│   ├── bus_status.json
│   └── gps/
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   ├── config/
│   │   ├── data/
│   │   ├── hooks/
│   │   ├── lib/
│   │   ├── pages/
│   │   ├── types/
│   │   ├── App.tsx
│   │   └── main.tsx
│   └── package.json
├── docs/
├── README.md
└── docker-compose.yml
```

The root `data/` directory contains the configured dataset. The `backend/data/` directory supports deployments where the backend directory is selected as the deployment root.

### Dataset integrity

The checked-in geography comes from OpenStreetMap stops and OSRM road shapes around Georgia Tech in Atlanta. Timetables, demand, GPS samples and vehicle status are synthetic. [Geography metadata](../data/network/geography_metadata.json) records the sources. Route 9 alternates 34- and 35-minute departure intervals to allow a 69-minute vehicle cycle.

[test_campus_data.py](../backend/tests/test_campus_data.py) checks stop order and snapped coordinates against the saved route shapes, segment distances against the OSRM legs, bus capacities and starting stops, passenger paths, trip history, GPS references, scenario IDs and both dataset copies. The test compares the frontend geometry with the backend copy. It cannot establish present-day road access or vehicle restrictions.

## 5. Data Models

The principal models represent the transportation network, scheduled services, demand, planning decisions, and evaluation results.

| Model | Purpose |
|---|---|
| `Stop` | Represents a campus stop and its geographic location |
| `Route` | Defines an ordered sequence of stops and route characteristics |
| `Vehicle` | Describes vehicle capacity, type, availability, and operating properties |
| `Trip` | Represents a scheduled service assigned to a route and vehicle |
| `Scenario` | Defines operating conditions and disruption parameters |
| `PassengerDemand` | Represents passenger groups, origins, destinations, and waiting requirements |
| `PlanningLimits`, `PlanningOptions` | Budget and extra-trip limits, plus solver, search allowance and evaluation horizon for planning |
| `TripAssignment` | Trip, route, vehicle, departure minute, intermediate holds and optional staging destination |
| `Plan` | Scheduled assignments, extra trips, unassigned IDs, plan type and solver status |
| `ValidationReport` | Describes plan feasibility and constraint findings |
| `SimulationResult` | Contains simulation metrics, events, and passenger outcomes |
| `EvaluateResponse` | Effective scenario, both plans, simulation results, comparison, notes and evaluation ID |
| `RecoveryResult` | Failure history, interrupted trips, future feasibility, reassigned or cancelled service and before/after metrics |

### Relationships

```mermaid
erDiagram
    NETWORK ||--o{ ROUTE : contains
    NETWORK ||--o{ VEHICLE : contains
    NETWORK ||--o{ TRIP : schedules
    ROUTE ||--o{ TRIP : serves
    VEHICLE ||--o{ TRIP : assigned
    ROUTE }o--o{ STOP : visits
    STOP ||--o{ DEMAND : origin
    STOP ||--o{ DEMAND : destination
    PLAN ||--o{ ASSIGNMENT : contains
    ASSIGNMENT }o--o| TRIP : references
    ASSIGNMENT }o--|| ROUTE : follows
    ASSIGNMENT }o--|| VEHICLE : uses
```

Extra assignments have their own IDs and do not reference a published trip. The core models live in [schemas](../backend/app/schemas), with simulation results in [simulation/models.py](../backend/app/simulation/models.py), evaluation responses in [api/evaluation.py](../backend/app/api/evaluation.py) and recovery results in [optimizer/recovery.py](../backend/app/optimizer/recovery.py).

## 6. API Contracts

The API uses JSON request and response bodies. Versioned application endpoints use the `/api/v1` prefix, except for the health check.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Check backend health |
| `GET` | `/api/v1/network` | Retrieve campus network data |
| `GET` | `/api/v1/scenarios` | List available scenarios |
| `POST` | `/api/v1/scenarios/{scenario_id}/run` | Run a scenario simulation |
| `POST` | `/api/v1/optimize` | Generate and validate a candidate plan |
| `POST` | `/api/v1/validate` | Validate a submitted plan |
| `POST` | `/api/v1/recover` | Reassign future service after a reported breakdown |
| `POST` | `/api/v1/evaluate` | Compare baseline and candidate performance |
| `GET` | `/api/v1/operations/overview` | Retrieve dashboard data |
| `GET` | `/api/v1/evaluations` | List evaluation summaries |
| `GET` | `/api/v1/evaluations/{evaluation_id}` | Retrieve an evaluation |
| `GET` | `/api/v1/runs/{run_id}` | Retrieve a simulation run |

### Main Evaluation Flow

Simulation Scenarios and Performance Lab both call `POST /api/v1/evaluate`. See [integration](INTEGRATION.md) for the payloads, response fields and PowerShell examples.

The endpoint loads the relevant inputs, uses a supplied baseline or creates a fallback baseline, and uses a supplied candidate or requests one from the optimizer. The candidate is validated before simulation. Feasible candidates are simulated and compared with the baseline.

The response includes the evaluation identifier, plans, available simulation results, comparison metrics, and related notes.

The separate optimization endpoint can generate and validate a plan without running the full evaluation workflow.

For interactive request and response schemas, run the backend and visit `/docs`.

## 7. End-to-End Workflows

### Operations Dashboard

1. The frontend requests `GET /api/v1/operations/overview`. No second network request is required for the timetable.
2. The backend loads the network, bus status and passenger demand. It groups demand by origin and minute and checks baseline capacity.
3. The response includes the timetable, travel minutes, distances, alerts and configured bus locations. The current dataset has no live ETA feed.
4. The page recalculates scheduled arrivals every 30 seconds using the browser clock. It marks next-day arrivals and shows daily demand separately.

### Recovery Planning and Evaluation

```mermaid
flowchart TD
    A[Select scenario] --> B[Resolve demand, limits and closures]
    B --> C[Simulate baseline even with findings]
    C --> D[Generate or load candidate]
    D --> E{Candidate passes validation?}
    E -- No --> F[Keep findings and empty deltas]
    E -- Yes --> G[Simulate candidate]
    G --> H[Calculate deltas]
    H --> I[Save evaluation and simulated runs]
    F --> I
    I --> J[Review in Performance Lab]
```

The baseline and candidate share the scenario, demand, simulation seed and horizon. The simulation window limits recorded events. The validator checks the full timetable.

### Breakdown recovery

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI
    participant Solver as Recovery planner
    Client->>API: Accepted plan, time, failures and earlier events
    API->>Solver: Validate prior plan and simulate disruption
    Solver->>Solver: Lock past trips and preserve staging
    Solver->>Solver: Try healthy assignments, then allow reassignment
    Solver-->>API: Future feasibility and metrics
    API-->>Client: Updated plan if feasible, plus breakdown history
```

The caller sends `POST /api/v1/recover` for each event and carries forward the accepted plan and `previous_breakdowns_min`. A failure during a trip can leave a historical violation even when future service is feasible. Inspect `future_feasible` before accepting the result.

### Evaluation Retrieval

Performance Lab fetches summaries, then loads the selected comparison by `evaluation_id`. A `run_id` identifies one simulation. New comparisons include scenario settings. Older evaluations display a warning when current settings are used. Map shapes come from the current network. Preserve the dataset revision and request body for exact input reconstruction.

## 8. Configuration and Deployment

### Environment Variables

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Frontend base URL for the backend API |
| `ROUTEPULSE_CORS_ORIGINS` | Comma-separated frontend origins permitted by the backend |
| `ROUTEPULSE_DATA_DIR` | Optional backend data directory override |
| `ROUTEPULSE_HISTORY_PATH` | SQLite file in a writable directory |
| `FRONTEND_URL` | Fallback CORS origin when `ROUTEPULSE_CORS_ORIGINS` is unset or empty |

The frontend Axios client defaults to `http://localhost:8000` and appends `/api/v1` when required.

For a deployed application, set `VITE_API_BASE_URL` to the backend's stable production origin. Configure `ROUTEPULSE_CORS_ORIGINS` with the exact frontend origin, including the scheme and hostname.

### Vercel Deployment

The repository includes entrypoints for deploying the backend from either the repository root or the `backend/` directory.

For deployments with `backend/` as the Vercel Root Directory, use the following steps.

1. Ensure `backend/api/index.py` is included.
2. Include the complete runtime dataset under `backend/data/`.
3. Use automatic dataset discovery or set `ROUTEPULSE_DATA_DIR` to the deployed dataset path.
4. Configure `ROUTEPULSE_CORS_ORIGINS` with the deployed frontend origin.
5. Set the frontend's `VITE_API_BASE_URL` to the backend's stable production domain.
6. Redeploy after changing environment variables.

Use `/health` to check the deployed backend.

### Local Development and Docker

Backend dependencies and development tooling are defined in `backend/pyproject.toml`. Frontend dependencies and scripts are defined in `frontend/package.json`.

The root `docker-compose.yml` builds the frontend with Node.js 24 and serves it through Nginx on port 5173. The API uses Python 3.12 on port 8000. Compose mounts `data/` read-only at `/app/data` and stores SQLite history on a named volume. See [README.md](../README.md) for installation and startup commands.

---

RoutePulse's architecture connects network data, scenario-based planning, independent validation, simulation, and performance comparison through a single dashboard and REST API.
