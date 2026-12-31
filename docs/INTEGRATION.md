# Frontend and Backend Integration

## 1. Communication

The React frontend uses Axios through `frontend/src/api/client.ts` to communicate with the FastAPI backend.

The client uses `VITE_API_BASE_URL` as the backend origin and appends `/api/v1` unless the configured value already ends with that path. Requests use JSON and have a 15-second timeout.

## 2. API Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/operations/overview` | Loads operational data, including routes, stops, vehicles, trips, demand, and alerts. Route fields include `segmentTravelMin` rounded per segment by the simulator and `segmentDistanceKm`. |
| `GET /api/v1/network` | Loads route segment travel and distance details. |
| `GET /api/v1/scenarios` | Provides scenarios for the Recovery Planner and Performance Lab. |
| `POST /api/v1/recover` | Replans future trips after a breakdown event. |
| `POST /api/v1/evaluate` | Evaluates baseline and candidate plans. |
| `GET /api/v1/evaluations` | Loads recent evaluation summaries. |
| `GET /api/v1/evaluations/{evaluation_id}` | Loads details for a selected evaluation. |

The frontend's primary optimization workflow uses `/api/v1/evaluate` rather than the plan-only `/api/v1/optimize` endpoint.

## 3. Requests and Responses

The backend returns JSON responses. Pydantic models validate and serialize responses for endpoints that define a `response_model`. The operations overview is returned as JSON assembled by its router.

Frontend API modules map backend `snake_case` fields into frontend domain types. Operations uses the overview response for both the timetable and its segment durations. The network endpoint remains available for detailed planning data.

React hooks and pages handle loading states and request failures. If data cannot be loaded, an error message is displayed. Optimization errors reset the run state and are shown in the Recovery Planner or Performance Lab.

## 4. Request Flow

```mermaid
flowchart TD
    A[React Pages and Hooks]
    B[Axios API Client]
    C[FastAPI API Routers]
    D[Network and Scenario Data]
    E[JSON Response]
    F[Frontend Data Mapping]
    G[Dashboard and Results]

    A --> B
    B -->|HTTP Request| C
    C --> D
    D --> C
    C -->|JSON Response or HTTP Error| B
    B --> E
    E --> F
    F --> G
```

The frontend sends HTTP requests through Axios. FastAPI processes requests using the relevant API routes and returns JSON responses or HTTP errors. The frontend maps the returned data into its own types and displays the results.

## 5. Configuration

### Local Development

Set the backend URL in `frontend/.env.local`:

```env
VITE_API_BASE_URL=http://localhost:8000
```

Run the FastAPI backend on port `8000` and the Vite frontend on port `5173`.

The backend must allow the frontend origin through `ROUTEPULSE_CORS_ORIGINS`.

### Deployment

Configure the following environment variables:

| Variable | Purpose |
| --- | --- |
| `VITE_API_BASE_URL` | Backend production URL used by the frontend. |
| `ROUTEPULSE_CORS_ORIGINS` | Frontend origin or origins allowed by the backend. |
| `ROUTEPULSE_DATA_DIR` | Directory containing the backend's network, scenario, and other required data files. |

Set `VITE_API_BASE_URL` in the frontend deployment to the backend's production URL. Set `ROUTEPULSE_CORS_ORIGINS` in the backend environment to include the deployed frontend's origin.

After changing frontend environment variables, rebuild and redeploy the frontend if required by the hosting platform.
## 6. Planning inputs and history

New evaluations include a `scenario` snapshot of the planning settings. Older evaluation records may omit it. The scenario list comes from the configured dataset. See [scenario configuration](SCENARIOS.md). The evaluation and optimization endpoints accept a positive `evaluation_horizon_min`, a nonnegative `max_extra_trips` and a positive `time_limit_seconds`. A request can tighten a scenario limit. The API uses `solver` set to `cp_sat` by default. Use `greedy` for comparison. The optional nonnegative `operating_budget` caps the full timetable including travel between trips. Submit the same budget and extra-trip limit to validation and recovery. Check `feasible` before using a plan. A diagnostic plan can exceed the budget.

When demand is omitted, validation and evaluation load the configured demand file. An explicit empty list represents zero passengers. Missing demand leaves capacity unverified. To validate a custom evaluation, supply the same demand. Connection buffers must be nonnegative.

The evaluation list returns summaries. Fetch a single evaluation for event logs, validation details and plans. Responses support gzip. Local SQLite history retains 30 evaluations and 100 runs. Serverless storage is temporary.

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

The search keeps departure times fixed. Trips that started before `current_min` keep their vehicle. The first attempt keeps healthy assignments. A second attempt can reassign healthy vehicles and drop future extra departures. Required trips remain mandatory. The default search allowance is three seconds. A late failure can leave too little time for another bus to reach the origin.

Use the returned plan only when `future_feasible` is true. The full validation report retains historical breakdowns for interrupted trips. Those passengers are recorded as affected and the service is not replayed on a new bus. Both metric sets use the same disruption history. For a later event send the accepted plan and the returned `breakdowns_min` as `previous_breakdowns_min`. Keep the same demand if it was supplied explicitly.

Preserve `stage_to_stop_id` and `stop_holds_min` when passing a plan between endpoints. A replacement bus can use travel started before the event only when the accepted schedule already sends it to that origin. Recovery preserves completed and in-progress staging moves. An older plan without staging information can still lack a reachable replacement.

For a late breakdown test, generate a new normal plan and send `current_min` equal to 720 with `failed_vehicle_ids` set to `["BUS10"]`. Inspect `reassigned_trip_ids`, `before.skipped_trips` and `after.skipped_trips`.
