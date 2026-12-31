# RoutePulse — Optimization & Validation

## Overview

RoutePulse schedules trips on configured routes. It can change departure times, reassign buses, add service and, when enabled, hold buses at intermediate stops. It keeps boarding stops in their configured order. A road closure changes travel between stops. A vehicle reassignment can leave the road shape unchanged.

See [scenario definitions](SCENARIOS.md), [architecture](architecture.md) and [integration examples](INTEGRATION.md) for inputs, components and requests.

## 1. Optimization

The planning API defaults to OR-Tools CP-SAT. Set `solver` to `greedy` for a heuristic comparison. The API calls [solve.py](../backend/app/optimizer/solve.py) with the chosen solver. Direct Python calls to `optimize` default to `greedy`, so pass `solver="cp_sat"` explicitly to reproduce the dashboard.

1. **Prepare the baseline.** [fallback.py](../backend/app/optimizer/fallback.py) uses published assignments and applies vehicle delays. Trips assigned to unavailable buses enter `unassigned_trip_ids`.
2. **Build a starting plan.** The greedy planner ranks feasible assignments and demand gaps. CP-SAT starts from a greedy plan with at most one extra trip, or none when forbidden. The starting search can temporarily ignore the budget. Final validation always uses the effective limits.
3. **Adjust departures.** [timing.py](../backend/app/optimizer/timing.py) searches whole minutes inside departure windows. It preserves vehicle and route order, allows for empty travel and estimates coverage and waiting time from passenger arrival windows.
4. **Repair overloads.** [capacity_service.py](../backend/app/optimizer/capacity_service.py) tries departures on either side of an overloaded trip. It recalculates segment loads including extra service, reassigns vehicles and checks for fewer hard violations. The planner can retime a repaired schedule. If holds are allowed, [relief.py](../backend/app/optimizer/relief.py) can also search intermediate boarding times.
5. **Assign vehicles.** [cp_sat.py](../backend/app/optimizer/cp_sat.py) considers up to 60 ranked optional departures in addition to the starting plan. It estimates each passenger group's best gain across competing services, avoiding repeated credit. Simulated peak loads guide vehicle selection. When the validator finds insufficient capacity, the solver can exclude undersized assignments and retry.
6. **Check the result.** The planner favors a valid candidate over an invalid starting plan. For two valid schedules, it can accept an equal or lower simulated score. Validation runs independently at the API boundary before candidate metrics are published.

### Service extensions

Headway is the time between successive departures on a route. The model checks minimum spacing and requires a continuous sequence of departures within the maximum gap. For example, with a 40-minute maximum and a last departure at 18:00, a new 19:10 trip needs an intermediate departure such as 18:35. Both trips must still satisfy fleet availability, minimum spacing and cost limits. The same rule applies before the first departure.

### Scoring and search limits

[scoring.py](../backend/app/optimizer/scoring.py) compares plans using the following weights. `objective_weights` can override individual entries with finite, nonnegative numbers. Lower scores are preferred.

| Key | Default | Quantity multiplied by the weight |
|---|---:|---|
| `operating_cost` | 1 | Simulated service and empty travel cost |
| `vehicle_km` | 1 | Total simulated vehicle kilometres |
| `deadhead_km` | 1 | Additional penalty for empty kilometres |
| `vehicle_changes` | 500 | Scheduled trips assigned to a different vehicle |
| `unassigned_services` | 100,000 | Missing scheduled assignments or declared unassigned count, whichever is larger |
| `passenger_wait` | 1 | Average boarding wait multiplied by completed journeys |
| `unserved_passengers` | 100 | Requested journeys that did not finish |
| `constraint_violations` | 250,000 | Hard violations plus unverified constraints |

The timing and assignment models use estimates during search. The simulation score compares the resulting schedules. A zero penalty never removes a required check.

The default CP-SAT allowance is eight seconds. Model construction, validation and simulation can add time. The vehicle assignment solver uses eight workers. For more than 100 jobs ending at a common terminal, it can fix eligible first trips and restrict alternatives to reduce search time. Solutions can differ across runs.

| Status | Interpretation |
|---|---|
| `CP_SAT_OPTIMAL` | Optimal for the assignment model with the chosen departures and alternatives. The full simulation objective can still have a better solution outside this search. |
| `CP_SAT_FEASIBLE` | The assignment solver found a solution without proving optimality. |
| `CP_SAT_*_FALLBACK` | The planner retained its verified starting plan. |
| `CP_SAT_NO_VALID_PLAN` | The search did not produce a verified schedule. Review the findings. |
| `BASELINE_RETAINED` | The greedy planner kept the original assignment. Check its validation report. |

### Operating budget

`operating_budget` covers all planned service and repositioning kilometres at the assigned vehicles' rates. The validator rounds the total to cents and reports `planned_cost` and, when applicable, `OPERATING_BUDGET_EXCEEDED`. A shorter horizon or an interrupted trip can reduce simulated cost without reducing the planned charge. `max_extra_trips` is a separate limit. A request can tighten either scenario cap. See [budgeted planning and validation](INTEGRATION.md#budgeted-planning-and-validation).

## 2. Constraint Validation

The validator in [constraints.py](../backend/app/validation/constraints.py) sets `feasible` to true only when `violations` and `unverified_constraints` are both empty. Check both lists even when `hard_violation_count` is zero.

| Check | Examples of findings |
|---|---|
| Scheduled coverage and unique IDs | `UNASSIGNED_TRIP`, `DUPLICATE_ASSIGNMENT`, `RESERVED_TRIP_ID` |
| Route and vehicle eligibility | `ROUTE_MISMATCH`, `VEHICLE_TYPE_INCOMPATIBLE`, `VEHICLE_UNAVAILABLE`, `VEHICLE_BREAKDOWN` |
| Departure windows and spacing | `DEPARTURE_WINDOW`, `HEADWAY_TOO_SHORT`, `HEADWAY_EXCEEDED` |
| Turnaround and empty travel | `VEHICLE_OVERLAP`, `INSUFFICIENT_TURNAROUND`, `INSUFFICIENT_REPOSITIONING`, `STAGING_MISMATCH` |
| Capacity and intermediate stops | `CAPACITY_EXCEEDED`, `CAPACITY_UNVERIFIED`, `INVALID_STOP_HOLD` |
| Optional transfer checks | `MISSED_CONNECTION`, `TRANSFER_UNVERIFIED` |
| Service limits | `EXTRA_TRIP_LIMIT`, `OPERATING_BUDGET_EXCEEDED` |

On each assignment, `stop_holds_min` maps intermediate stop IDs to positive whole minutes. Passengers alight on arrival and board at the end of the hold. Holding extends the arrival time used for vehicle availability, transfers, turnaround and empty travel. The validator rejects holds at terminals or unknown stops and enforces the per-trip limit.

A bus that can reach its next origin in time to cover an earlier departure can stage there after turnaround. The assignment records this destination as `stage_to_stop_id`. The simulator emits `STAGING_START` and `STAGING_ARRIVAL` and charges the completed movement once. The validator includes the trip to the staging stop in the budget, including after a breakdown removes the next service.

Trip IDs must be unique across regular and extra trips. Extras cannot use a scheduled ID. An assignment cannot also appear in the unassigned list.

The first trip must start at the vehicle’s configured stop. Each subsequent departure must allow time for the preceding trip, its turnaround and empty travel to the new origin. The engine rounds each segment to the nearest minute with a one-minute minimum for positive durations. It estimates empty travel over the bidirectional route graph, choosing the fastest path and then the shortest distance. Missing paths prevent feasibility.

The solver can simulate diagnostic plans during scoring. The final comparison only includes a candidate that passed independent validation. The baseline can fail validation. Check its findings and skipped trips before interpreting differences.

### Breakdown recovery

[recovery.py](../backend/app/optimizer/recovery.py) receives an accepted plan and a new failure time. Departures before the event stay fixed. Recovery first tries to keep healthy assignments, then can reassign healthy vehicles and cancel eligible future extras. It preserves required trips, departure times and staging moves already in progress.

Use `future_feasible` for recovery decisions. The full validation report can retain `VEHICLE_BREAKDOWN` for a trip interrupted before replanning. Other violations or unverified checks prevent acceptance. The simulation records affected passengers without replaying the interrupted trip. See the [BUS02 and BUS10 examples](INTEGRATION.md#7-breakdown-recovery).

## 3. Transportation Simulation

RoutePulse uses discrete-event simulation to model passenger and vehicle activity under configured scenarios.

Key metrics include:

- Passenger waiting time.
- Served, unserved, and abandoned passengers.
- Capacity violations.
- Vehicle distance and operating costs, where available.
- Vehicle breakdown effects.

Both plans use the same window starting at the earliest scheduled departure window or demand arrival. Validation covers the full timetable. The horizon limits simulated events. A passenger is served upon reaching the destination. Wait statistics cover passengers who boarded. Passenger transfers are not simulated, so missed connections are null.

`vehicle_km` and `operating_cost` include completed service segments and charged empty travel, including staging. The API also exposes service and deadhead distances and costs separately. Departures and arrivals count trips. Skipped trips are excluded from service totals.

`onboard_hold_passenger_min` measures the combined delay for riders already on board during intermediate holds. For example, five riders held for two minutes incur ten passenger-minutes. The simulator records a `STOP_HOLD` event and stops counting at a breakdown or the evaluation horizon. Average platform wait excludes time on board.

`unserved_passengers` equals total demand minus completed journeys. It includes riders who left after waiting, riders still waiting and riders stranded by a breakdown or the end of the window.

`capacity_violations` counts segment findings for unmet eligible demand after later boarding opportunities. `onboard_overloads` counts actual excess onboard loads. Boarding is capped at the available seats. A passenger can remain unserved even when no capacity violation occurs, for example if no service arrives within the wait limit.

## 4. Baseline Comparison

Both plans receive the same scenario, demand, seed and simulation window. The baseline is simulated even if it fails validation. A rejected candidate returns findings with `candidate` set to null and no deltas. Where both results exist, `comparison.deltas` uses candidate minus baseline.

In the [normal reference run](SCENARIOS.md#reference-results), demand stayed at 4,003. Unserved passengers fell from 1,092 to 234. The reduction was `(1092 - 234) / 1092 = 78.6%`. The candidate served `3769 / 4003 = 94.2%` of total demand. These percentages answer different questions. Operating cost rose by 12.0%.

## 5. End-to-End Workflow

```mermaid
flowchart TD
    A[Resolve scenario, network and demand] --> B[Simulate baseline]
    A --> C[Generate or load proposed plan]
    C --> D{No violations or unverified checks?}
    D -- Yes --> E[Simulate candidate]
    D -- No --> F[Return candidate findings]
    B --> G[Save comparison and notes]
    E --> G
    F --> G
    G --> H[Review in Performance Lab]
```

## 6. System Interaction

```mermaid
flowchart LR
    A[API client] --> B[FastAPI]
    B --> C[Planning]
    B --> D[Breakdown recovery]
    C --> E[Independent checks]
    D --> E
    E --> F[Simulation and findings]
    F --> G[Evaluation or recovery response]
    G --> A
```

Only evaluation and scenario run requests write simulation history. A recovery client must keep the accepted plan and breakdown history for the next event.

## 7. Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend API | FastAPI |
| Planning | OR-Tools CP-SAT and Python greedy optimizer |
| Validation | Constraint validator |
| Simulation | Discrete-event simulation |
| Data Models | Pydantic |
| Evaluation history | SQLite |
| Visualization | Recharts, Leaflet |

## Summary

**Generate Plan → Validate → Simulate → Compare → Review**

RoutePulse combines vehicle assignment planning, independent constraint validation, and simulation-based evaluation to support more informed campus transportation decisions.
