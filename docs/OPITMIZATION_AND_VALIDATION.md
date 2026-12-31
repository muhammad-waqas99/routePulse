# RoutePulse — Optimization & Validation

## Overview

RoutePulse generates candidate vehicle assignment plans, validates operational constraints, simulates transportation activity, and compares results against a baseline plan.

## 1. Optimization

The planning API defaults to OR-Tools CP-SAT. Set `solver` to `greedy` to run the original heuristic. The default CP-SAT search allowance is eight seconds. Building the model, validation and simulation can add time. The search can return different feasible solutions under a time limit.

1. Build a greedy starting schedule with up to one relief departure.
2. Search departure windows in whole minutes while preserving vehicle and route order. The model estimates passenger coverage and waiting time. Keep a retimed plan only if independent validation passes and simulated weighted cost improves.
3. Try nearby relief departures for overloaded trips when additional service is allowed. Recalculate boarding loads, including extra trips, and check vehicle assignments. If a capacity finding remains and the scenario permits holding, search nearby departures and intermediate boarding times. The model assigns demand groups to their first eligible visit on the affected route, constrains segment loads and reserves time for the largest buses. The assignment model then checks actual vehicle availability.
4. Assign buses to trips and consider up to 60 ranked extra departures. Service can extend beyond the timetable when each selected departure connects to the existing service within the route's headway limits. The model enforces compatibility, availability, turnaround, empty travel and the budget. Simulated peak loads guide bus selection. The model estimates the best wait reduction per passenger group across competing departures. If validation detects a capacity shortfall, the solver can exclude undersized assignments and retry within the remaining time. For large networks with a common terminal and over 100 jobs, the search fixes eligible first jobs and limits alternative buses for scheduled trips to reduce solve time. Extra departures can use vehicles freed by reassigning other trips.
5. Check full passenger allocation and timetable constraints independently. Compare valid candidates by simulation score. A fallback status identifies a retained starting plan. If validation fails, the API returns findings and omits candidate performance.

`CP_SAT_OPTIMAL` applies only to the assignment model with its chosen departure times and candidate set. It does not certify global optimality of the simulated passenger outcome. `CP_SAT_NO_VALID_PLAN` means the search did not produce a validated schedule.

The optional `operating_budget` covers all planned service and repositioning kilometres at the assigned vehicles' rates. The validator rounds the total to cents and reports `planned_cost` and `OPERATING_BUDGET_EXCEEDED` when applicable. A shorter simulation horizon or an interrupted trip can reduce simulated cost without reducing this budget charge.

## 2. Constraint Validation

Each candidate plan is independently checked against the configured transportation network and operational requirements.

Validation covers:

- Trip coverage and vehicle assignments.
- Route and vehicle compatibility.
- Vehicle availability and scheduling conflicts.
- Departure windows, turnaround, and route headways.
- Passenger capacity when demand data is available.
- Transfer connections when sufficient connection data is provided.

On each assignment, `stop_holds_min` maps intermediate stop IDs to positive whole minutes. Passengers alight on arrival and board at the end of the hold. Holding extends the arrival time used for vehicle availability, transfers, turnaround and empty travel. The validator rejects holds at terminals or unknown stops and enforces the per-trip limit.

A bus that can reach its next origin in time to cover an earlier departure can stage there after turnaround. The assignment records this destination as `stage_to_stop_id`. The simulator emits `STAGING_START` and `STAGING_ARRIVAL` and charges the completed movement once. The validator includes the trip to the staging stop in the budget, including after a breakdown removes the next service.

Trip IDs must be unique across regular and extra trips. Extras cannot use a scheduled ID. An assignment cannot also appear in the unassigned list.

A bus starts at its configured stop. Each subsequent departure must allow time for the preceding trip, its turnaround and empty travel to the new origin. The engine rounds each segment to the nearest minute with a one-minute minimum for positive durations. It estimates empty travel over the bidirectional route graph, choosing the fastest path and then the shortest distance. Missing paths prevent feasibility.

The solver can simulate diagnostic plans during scoring. The final comparison only includes a candidate that passed independent validation. The baseline can fail validation. Check its findings and skipped trips before interpreting differences.

## 3. Transportation Simulation

RoutePulse uses discrete-event simulation to model passenger and vehicle activity under configured scenarios.

Key metrics include:

- Passenger waiting time.
- Served, unserved, and abandoned passengers.
- Capacity violations.
- Vehicle distance and operating costs, where available.
- Vehicle breakdown effects.

Both plans use the same window starting at the earliest scheduled departure window or demand arrival. Validation covers the full timetable. The horizon limits simulated events. A passenger is served upon reaching the destination. Wait statistics cover passengers who boarded. Passenger transfers are not simulated, so missed connections are null.

`vehicle_km` and `operating_cost` include completed service segments and empty repositioning to executed trips. The API also exposes service and deadhead distances and costs separately. Departures and arrivals count trips. Skipped trips are excluded from service totals.

`onboard_hold_passenger_min` measures the combined delay for riders already on board during intermediate holds. For example, five riders held for two minutes incur ten passenger-minutes. The simulator records a `STOP_HOLD` event and stops counting at a breakdown or the evaluation horizon. Average platform wait excludes time on board.

`capacity_violations` counts segment findings for unmet eligible demand after later boarding opportunities. `onboard_overloads` counts actual excess onboard loads. Boarding is capped at the available seats. A passenger can remain unserved even when no capacity violation occurs, for example if no service arrives within the wait limit.

## 4. Baseline Comparison

The baseline and candidate plans are evaluated under the same configured scenario and evaluation settings.

The comparison highlights changes in passenger service, waiting time, capacity violations, vehicle distance, and operating cost where available.

Results help users understand performance improvements and trade-offs without assuming every candidate will outperform the baseline.

## 5. End-to-End Workflow

```mermaid
flowchart TD
    A[Load Network and Demand]
    B[Select Scenario]
    C[Generate Candidate Plan]
    D[Validate Constraints]
    E{Candidate Feasible?}
    F[Review Validation Findings]
    G[Simulate Baseline and Candidate]
    H[Compare Performance Metrics]
    I[Display Results in Dashboard]

    A --> B --> C --> D --> E
    E -- No --> F
    E -- Yes --> G
    G --> H --> I
```

## 6. System Interaction

```mermaid
flowchart LR
    A[React Frontend]
    B[FastAPI Backend]
    C[CP-SAT or Greedy Optimizer]
    D[Constraint Validator]
    E[Simulation Engine]
    F[Comparison Module]
    G[Performance Results]

    A <--> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
    G --> B
```

## 7. Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend API | FastAPI |
| Planning | OR-Tools CP-SAT and Python greedy optimizer |
| Validation | Constraint validator |
| Simulation | Discrete-event simulation |
| Data Models | Pydantic |
| Visualization | Recharts, Leaflet |

## Summary

**Generate Plan → Validate → Simulate → Compare → Review**

RoutePulse combines vehicle assignment planning, independent constraint validation, and simulation-based evaluation to support more informed campus transportation decisions.
