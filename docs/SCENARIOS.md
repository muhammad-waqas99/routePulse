# Scenario configuration

These scenarios use configured inputs. Their results are simulated estimates. Run them in Simulation Scenarios or send a request to `POST /api/v1/evaluate`.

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

The normal timetable uses the 900 configured origin and destination groups. Route 9 uses alternating 34- and 35-minute departure intervals so each of its two buses has a 69-minute cycle including the return and turnaround. Demand multipliers apply to each group for the entire service day. The simulator rounds each adjusted group to a whole passenger count. The stress scenarios are synthetic assumptions, not observations of campus service.

Baseline and candidate use the same demand, closures, vehicle availability and horizon. Extra trips and repositioning can raise costs. Compare passenger coverage together with operating cost and distance. Older evaluations without a saved scenario snapshot can have different input settings.

The `max_trip_hold_min` setting defaults to zero. In `limited_service`, the ten-minute limit applies to the sum of all holds on one trip. The original departure windows, fleet capacities, passenger wait limits and zero extra-trip limit still apply. Set the hold limit to zero to test the original timing restrictions.

## Add a scenario

1. Copy `data/scenarios/normal.json` to a new file. Use letters, digits, underscores or hyphens. Set `scenario_id` to the filename without the extension.
2. Choose stop, vehicle and route IDs from `GET /api/v1/network`. Configure only the changes you need. Multipliers apply across the full window. Times are minutes from midnight and the horizon is a duration in minutes.
3. Copy the file to `backend/data/scenarios/` for backend-only deployments. Run tests from the backend directory and refresh the scenario list. The dashboard derives new names from IDs and reads descriptions from the API.
4. Inspect candidate validation, skipped trips, unserved passengers and total operating cost. Repeat with a zero extra-trip limit to isolate reassignment and schedule changes.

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

Run an existing scenario in PowerShell.

```powershell
$body = @{ scenario_id = "event_peak"; max_extra_trips = 8 } | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/evaluate -ContentType application/json -Body $body
$result.comparison.candidate_validation
$result.candidate.metrics
```

Set `operating_budget` to a nonnegative amount in the network's cost units to cap planned service and empty travel. To compare budget levels without editing scenario files, send the same scenario to `/api/v1/evaluate` with different budgets. Use the [recovery API](INTEGRATION.md#7-breakdown-recovery) to introduce a failure after accepting a schedule.

Use `closed_links` for pairs of adjacent stop IDs. A closure without a path returns HTTP 422. The graph is an approximation based on route segments. The Performance Lab comparison shows closed links and estimates detours from the current scenario settings and saved road geometry. The other maps display configured routes. Use `breakdowns_min` for failures at a specific time and `unavailable_vehicle_ids` for full-day outages. The simulator records stranded passengers. It does not dispatch a rescue bus or model passenger transfers.
