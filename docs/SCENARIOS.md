# Scenario configuration

Open **Simulation Scenarios**, select a scenario and choose **Run Optimization**. In **Performance Lab**, choose a saved run or select **Run analysis** for a new evaluation. Both actions that create evaluations send `scenario_id` to `POST /api/v1/evaluate`.

The files in [data/scenarios](../data/scenarios) define ten synthetic service days. Each uses a 780-minute window. For the supplied timetable and demand, the window starts at minute 415 (06:55) and ends at minute 1195 (19:55). Times are minutes from midnight.

| Scenario ID | Conditions |
|---|---|
| normal | Unmodified service and passenger demand |
| demand_surge | Demand at S08, S16, S18, S20, S25, S31 and S32 multiplied by 1.35 |
| traffic_delay | Travel times on R02, R05 and R06 multiplied by 1.35 |
| road_closure | The link between S05 and S01 is closed both ways. The model uses S36 for through travel and keeps existing boarding stops. |
| vehicle_failure | BUS02 unavailable for the entire window |
| fleet_shortage | BUS02, BUS08 and BUS14 unavailable for the entire window |
| mid_trip_breakdown | BUS02 stops at minute 463, during its first published trip. The planner knows the failure time in advance. |
| combined_disruption | BUS02 unavailable, R04 and R05 travel times multiplied by 1.15, demand at S08, S16 and S25 multiplied by 1.4 |
| event_peak | Event-day demand multiplied by 1.5 at S11, S12, S18, S20, S31, S32, S39 and S40 |
| limited_service | No extra departures. The planner can hold buses at intermediate stops for up to ten minutes per trip. |

The normal timetable covers 40 stops, 10 routes, 25 vehicles and 200 scheduled trips. The 900 origin and destination groups request 4,003 journeys. Route 9 uses alternating 34- and 35-minute departure intervals so each of its two buses has a 69-minute cycle including the return and turnaround. Demand multipliers apply to each group for the entire service day. The simulator rounds each adjusted group to a whole passenger count. The scenario names describe simulated conditions. For example, `event_peak` changes demand at the named stops for the whole window.

Baseline and candidate use the same demand, closures, vehicle availability and horizon. Extra trips and repositioning can raise costs. Compare passenger coverage together with operating cost and distance. Older evaluations without a saved scenario snapshot can have different input settings.

The `max_trip_hold_min` setting defaults to zero. In `limited_service`, the ten-minute limit applies to the sum of all holds on one trip. The original departure windows, fleet capacities, passenger wait limits and zero extra-trip limit still apply. Set the hold limit to zero to test the original timing restrictions.

## Reference results

The table records one local evaluation per scenario using revision [`8c8bbe2`](https://github.com/muhammad-waqas99/routePulse/commit/8c8bbe290afc2618a98e3d3b8b64110f8036feb3), OR-Tools 9.14.6206, seed 42, the default CP-SAT search allowance and the bundled inputs. No request overrides were applied. Each row compares the published timetable under the disruption with a candidate for the same day. The figures are simulation results. They do not measure changes between software versions.

| Scenario | Demand | Unserved before | Unserved after | Reduction | Extra trips | Cost change |
|---|---:|---:|---:|---:|---:|---:|
| `normal` | 4,003 | 1,092 | 234 | 78.6% | 23 | +12.0% |
| `combined_disruption` | 4,253 | 1,293 | 279 | 78.4% | 23 | +14.7% |
| `demand_surge` | 4,427 | 1,286 | 248 | 80.7% | 27 | +13.8% |
| `event_peak` | 4,508 | 1,291 | 248 | 80.8% | 32 | +16.1% |
| `fleet_shortage` | 4,003 | 1,366 | 299 | 78.1% | 20 | +23.6% |
| `limited_service` | 4,003 | 1,092 | 583 | 46.6% | 0 | +0.2% |
| `mid_trip_breakdown` | 4,003 | 1,134 | 247 | 78.2% | 22 | +14.2% |
| `road_closure` | 4,003 | 1,202 | 215 | 82.1% | 22 | +17.6% |
| `traffic_delay` | 4,003 | 1,355 | 226 | 83.3% | 23 | +19.0% |
| `vehicle_failure` | 4,003 | 1,134 | 247 | 78.2% | 22 | +14.2% |

Reduction is the decrease in unserved passengers divided by the baseline unserved count. Cost change uses the simulated baseline operating cost. All ten baselines had validation findings. All ten candidates passed independent validation with zero skipped trips, capacity violations and onboard overloads. A rider can still miss the last eligible departure or exceed the wait limit.

- `normal` served 858 additional riders. The candidate used 23 more departures.
- `limited_service` served 509 additional riders without extra trips. Riders already on board incurred 154 passenger-minutes of holding time.
- `fleet_shortage` left 21 baseline trips unassigned. A missing assignment is separate from a scheduled trip skipped during simulation.

Parallel search can choose different schedules even with the same simulation seed. Two local `road_closure` evaluations left 215 and 229 riders unserved. Recheck feasibility, demand and costs on each run.

### Reproduce the comparison

With the local API running, use PowerShell to request the default settings for one scenario. Change `normal` to any ID in the table. Each request saves an evaluation and its simulated runs in [local history](INTEGRATION.md#6-planning-inputs-and-history).

```powershell
$api = "http://127.0.0.1:8000/api/v1"
$body = @{ scenario_id = "normal" } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri "$api/evaluate" -ContentType application/json -Body $body
$result.comparison.candidate_validation
$result.baseline.metrics
if ($result.candidate) {
    $result.candidate.metrics
    $result.candidate_plan.extra_trips.Count
    $result.comparison.deltas
} else {
    $result.notes
}
```

## Add a scenario

1. Copy `data/scenarios/normal.json` to a new file. Use letters, digits, underscores or hyphens. Set `scenario_id` to the filename without the extension.
2. Choose stop, vehicle and route IDs from `GET /api/v1/network`. Configure only the changes you need. Multipliers apply across the full window. Times are minutes from midnight and the horizon is a duration in minutes.
3. Copy the new file to `backend/data/scenarios/`. Update `counts.scenarios` in both copies of `network/geography_metadata.json` under `data/` and `backend/data/`. Keep both datasets identical.
4. Run `.\.venv\Scripts\python.exe -m pytest -q tests/test_campus_data.py` from `backend/`. Confirm `GET /api/v1/scenarios` lists the new ID, then reload the dashboard. It derives a name from the ID and reads the description from the API.
5. Inspect candidate validation, skipped trips, unserved passengers and total operating cost. Repeat with a zero extra-trip limit to isolate reassignment and schedule changes.

For example, save this configuration as `rain_delay.json`.

```json
{
  "scenario_id": "rain_delay",
  "description": "Slower travel on two campus routes.",
  "evaluation_horizon_min": 780,
  "travel_time_multipliers": {"R02": 1.2, "R04": 1.15},
  "max_extra_trips": 8
}
```

The following PowerShell example runs the bundled `event_peak` scenario with a tighter trip limit. This cap changes the result compared with the default run.

```powershell
$body = @{ scenario_id = "event_peak"; max_extra_trips = 8 } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/evaluate -ContentType application/json -Body $body
$result.comparison.candidate_validation
if ($result.candidate) { $result.candidate.metrics } else { $result.notes }
```

Set `operating_budget` to a nonnegative amount in the network's cost units to cap planned service and empty travel. To compare budget levels without editing scenario files, send the same scenario to `/api/v1/evaluate` with different budgets. Use the [recovery API](INTEGRATION.md#7-breakdown-recovery) to introduce a failure after accepting a schedule.

Use `closed_links` for pairs of adjacent stop IDs. A closure without a path returns HTTP 422. The graph is an approximation based on route segments. The Performance Lab comparison shows closed links and estimates detours from the saved scenario settings and current road geometry. For older evaluations without a snapshot, it uses current settings and shows a warning. The other maps display configured routes. Use `breakdowns_min` for failures at a specific time and `unavailable_vehicle_ids` for full-day outages. The simulator records stranded passengers. It does not dispatch a rescue bus or model passenger transfers.
