# Frontend and Backend Integration

## 1. Communication

The React frontend uses Axios through `frontend/src/api/client.ts` to communicate with the FastAPI backend.

The client uses `VITE_API_BASE_URL` as the backend origin and appends `/api/v1` unless the configured value already ends with that path. Requests use JSON and have a 15-second timeout.

## 2. API Endpoints

### Dashboard requests

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/operations/overview` | Load stops, routes, bus positions, trips, demand and alerts in one response. |
| `GET /api/v1/scenarios` | Load available scenarios for Simulation Scenarios and Performance Lab. |
| `POST /api/v1/evaluate` | Create and save a comparison with plans, findings and simulation results. |
| `GET /api/v1/evaluations` | List recent summaries, newest first. |
| `GET /api/v1/evaluations/{evaluation_id}` | Read the selected evaluation, including its scenario, plans and event records. |

### Additional API operations

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Check whether the API is responding. |
| `GET /api/v1/network` | Read the canonical network and unrounded segment data. |
| `POST /api/v1/optimize` | Generate and validate a plan using configured demand. |
| `POST /api/v1/validate` | Check a submitted plan, optional demand and connection buffers. |
| `POST /api/v1/scenarios/{scenario_id}/run` | Simulate the baseline by default. Set `include_optimized` to true to request a candidate and `run_baseline` to false to omit the baseline. |
| `GET /api/v1/runs/{run_id}` | Retrieve a stored simulation. |
| `POST /api/v1/recover` | Reassign future trips after a caller reports a breakdown. |

See the [OpenAPI schema](http://127.0.0.1:8000/openapi.json) for request bodies. Use the API directly for custom budgets, solver selection or event recovery.

## 3. Requests and Responses

### Operations

The overview uses `camelCase`. Each route includes `stopIds`, `segmentTravelMin` and `segmentDistanceKm`. The server rounds each travel segment with the simulator's rule. Trips have `departureTime` in `HH:MM`. A vehicle's `routeId` identifies its first scheduled trip. The route table uses all scheduled assignments.

Demand records aggregate passengers by origin and arrival minute. The dashboard totals them for daily demand. `etas` is empty in the supplied snapshot. The map and stop panel share a timetable calculation that checks the browser clock every 30 seconds and marks next-day arrivals.

### Evaluations

Planning endpoints use `snake_case`. The adapters in [optimization.ts](../frontend/src/api/optimization.ts) and [evaluation.ts](../frontend/src/api/evaluation.ts) map plans and metrics for display. Both **Run Optimization** and **Run analysis** send a scenario ID to `POST /api/v1/evaluate`.

```json
{"scenario_id": "normal"}
```

| Response field | How to use it |
| --- | --- |
| `evaluation_id`, `created_at`, `scenario` | Identify the comparison and inspect the effective scenario settings. |
| `baseline_plan`, `candidate_plan` | Compare assignments, departure minutes, extra services and unassigned trip IDs. |
| `baseline`, `candidate` | Inspect each simulation's `run_id`, `metrics`, `validation`, `events` and `vehicle_histories`. |
| `comparison.candidate_validation` | Inspect `feasible`, `hard_violation_count`, `violations`, `unverified_constraints` and `planned_cost`. |
| `comparison.deltas`, `comparison.directions` | Each delta is candidate minus baseline. A negative delta is favorable for waiting time and unfavorable for served passengers. |
| `notes` | Read baseline issues, time-limit notices and reasons a candidate was omitted. |

HTTP 200 can describe an infeasible plan. When `candidate` is null, `comparison.deltas` is empty. A missing scenario or expired history ID returns 404. Invalid inputs such as an unknown vehicle in a breakdown event return 422.

## 4. Request Flow

```mermaid
flowchart TD
    A[Simulation Scenarios or Performance Lab] --> B[Axios]
    B --> C[POST evaluate]
    C --> D[Resolve inputs and simulate baseline]
    D --> E[Generate or read candidate]
    E --> F{Validated?}
    F -- Yes --> G[Simulate candidate and compare]
    F -- No --> H[Keep baseline and findings]
    G --> I[(SQLite history)]
    H --> I
    I --> J[GET summaries and selected detail]
    J --> K[Performance Lab]
```

Performance Lab refreshes the summary list and selects the new evaluation by ID. Reading a saved evaluation does not run the optimizer again.

## 5. Configuration

### Local Development

Follow the [startup instructions](../README.md#getting-started). Vite reads `frontend/.env.local`. The following value matches the default.

```env
VITE_API_BASE_URL=http://localhost:8000
```

The default allowed origins are `http://localhost:5173` and `http://127.0.0.1:5173`. A custom list replaces the defaults. Set the backend environment before starting Uvicorn. The client timeout covers the entire request, including model construction, validation, simulation and transfer.

### Deployment

Configure the following environment variables:

| Variable | Purpose |
| --- | --- |
| `VITE_API_BASE_URL` | Backend production URL used by the frontend. |
| `ROUTEPULSE_CORS_ORIGINS` | Frontend origin or origins allowed by the backend. |
| `ROUTEPULSE_DATA_DIR` | Optional dataset directory containing `network/`, `scenarios/` and the supporting JSON files. |
| `ROUTEPULSE_HISTORY_PATH` | Writable SQLite file for evaluations and individual runs. |

Rebuild the frontend after changing the API origin. Include the deployed frontend's exact origin in the backend CORS list.

## 6. Planning inputs and history

| Input | Endpoints and behavior |
| --- | --- |
| `solver`, `time_limit_seconds` | `optimize`, `evaluate` and scenario `run` accept `cp_sat` (default) or `greedy` and a positive search allowance. Recovery uses CP-SAT with its own allowance. |
| `evaluation_horizon_min` | A positive duration overrides the scenario window for `optimize`, `evaluate` and scenario `run`. Full-timetable validation still applies. |
| `operating_budget`, `max_extra_trips` | Nonnegative limits for planning, validation, scenario runs and recovery. The stricter of request and scenario limits applies. |
| `objective_weights` | `optimize` and `evaluate` accept [scoring weights](OPITMIZATION_AND_VALIDATION.md#scoring-and-search-limits) when generating a candidate. |
| `demand` | `evaluate`, `validate`, scenario `run` and `recover` accept passenger groups. Omission loads configured demand. An explicit empty list means zero passengers. Missing demand leaves capacity unverified. |
| `baseline_plan`, `candidate_plan` | Supply either plan to `evaluate` to replace the corresponding default. Scenario `run` accepts `plan` for its baseline and returns `optimized` for its candidate. |
| `connections` | Only `validate` accepts transfer checks with `from_trip_id`, `to_trip_id` and a nonnegative `buffer_min`. A missing buffer leaves the check unverified. |

### Budgeted planning and validation

The budget covers planned service and empty travel in model cost units. Keep the same scenario, limits and demand when passing a plan to another endpoint.

```powershell
$api = "http://127.0.0.1:8000/api/v1"
$limits = @{
    scenario_id = "normal"
    operating_budget = 105000
    max_extra_trips = 20
}
$body = $limits | ConvertTo-Json
$proposal = Invoke-RestMethod -Method Post -Uri "$api/optimize" -ContentType application/json -Body $body
$proposal.validation
$validationBody = ($limits + @{ plan = $proposal.plan }) | ConvertTo-Json -Depth 12
$report = Invoke-RestMethod -Method Post -Uri "$api/validate" -ContentType application/json -Body $validationBody
$report.feasible
$report.planned_cost
```

A diagnostic plan can exceed the budget. Check `feasible` and the validation details before using it.

### Saved evaluations

SQLite retains the latest 30 evaluations and 100 runs independently. `evaluate` saves the baseline and any simulated candidate, then saves the comparison. Scenario `run` saves individual simulations only. Summary responses omit event payloads. Large responses support gzip.

New evaluations store the effective `scenario`. Older entries can lack this field, so Performance Lab identifies when it displays current settings instead. Geometry comes from the current network. Keep the original request and dataset revision to reproduce custom inputs. Serverless instance storage is temporary.

## 7. Breakdown recovery

Send the accepted plan and vehicle failure event to `POST /api/v1/recover`. Use minutes from midnight. The caller supplies events. There is no GPS subscription or automatic dispatch. The following PowerShell example uses the local API.

```powershell
$api = "http://127.0.0.1:8000/api/v1"
$inputPlan = @{ scenario_id = "normal"; solver = "cp_sat" } | ConvertTo-Json
$dispatch = Invoke-RestMethod -Method Post -Uri "$api/optimize" -ContentType application/json -Body $inputPlan
if (-not $dispatch.feasible) { throw "No valid starting schedule" }
$event = @{
    scenario_id = "normal"
    plan = $dispatch.plan
    current_min = 463
    failed_vehicle_ids = @("BUS02")
} | ConvertTo-Json -Depth 12
$recovery = Invoke-RestMethod -Method Post -Uri "$api/recover" -ContentType application/json -Body $event
$recovery.future_feasible
$recovery.interrupted_trip_ids
$recovery.before
$recovery.after
```

The `mid_trip_breakdown` scenario gives the planner advance warning. This example starts from `normal` and introduces the failure after planning. The search keeps departure times fixed. Trips that started before `current_min` keep their vehicle. The first attempt keeps healthy assignments. A second attempt can reassign healthy vehicles and drop future extra departures. Required trips remain mandatory. The default search allowance is three seconds. A late failure can leave too little time for another bus to reach the origin.

Use the returned plan only when `future_feasible` is true. The full validation report retains historical breakdowns for interrupted trips. Those passengers are recorded as affected and the service is not replayed on a new bus. Both metric sets use the same disruption history. For a later event send the accepted plan and the returned `breakdowns_min` as `previous_breakdowns_min`. Keep the same demand if it was supplied explicitly. If `future_feasible` is false, `plan` and `after` are null. Inspect `solver_status` and any available `validation` report. Review `cancelled_extra_trip_ids` even when recovery succeeds.

Preserve `stage_to_stop_id` and `stop_holds_min` when passing a plan between endpoints. A replacement bus can use travel started before the event only when the accepted schedule already sends it to that origin. Recovery preserves completed and in-progress staging moves. An older plan without staging information can still lack a reachable replacement.

For a late breakdown test, generate a new normal plan and send `current_min` equal to 720 with `failed_vehicle_ids` set to `["BUS10"]`. Inspect `reassigned_trip_ids`, `before.skipped_trips` and `after.skipped_trips`. In one local test with revision `8c8bbe2`, the accepted recovery reduced skipped trips from four to zero. The result depends on the starting assignments and staging moves.
