# RoutePulse — Optimization & Validation

## Overview

RoutePulse generates candidate vehicle assignment plans, validates operational constraints, simulates transportation activity, and compares results against a baseline plan.

## 1. Optimization

RoutePulse uses a deterministic greedy algorithm with weighted candidate scoring to generate vehicle assignments.

The planner considers vehicle availability, route compatibility, scheduling requirements, passenger demand, capacity, vehicle distance, and operating cost.

The planner ranks feasibility first, then hard and unverified finding counts, then weighted cost. A feasible baseline can win. When all candidates fail, the API returns a diagnostic plan and omits its performance comparison. The heuristic does not certify global optimality or prove infeasibility.

The planner tries capacity relief and departure changes within the allowed windows. It orders optional departures by estimated unmet demand per service kilometre with stable tie breaks. Each insertion rebuilds the chronological assignment schedule and checks subsequent trips. A configured extra-trip limit constrains the search. The optional time limit is a cooperative search budget. Final validation and simulation may extend the request duration.

## 2. Constraint Validation

Each candidate plan is independently checked against the configured transportation network and operational requirements.

Validation covers:

- Trip coverage and vehicle assignments.
- Route and vehicle compatibility.
- Vehicle availability and scheduling conflicts.
- Departure windows, turnaround, and route headways.
- Passenger capacity when demand data is available.
- Transfer connections when sufficient connection data is provided.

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
    C[Greedy Optimizer]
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
| Planning | Python greedy optimizer |
| Validation | Constraint validator |
| Simulation | Discrete-event simulation |
| Data Models | Pydantic |
| Visualization | Recharts, Leaflet |

## Summary

**Generate Plan → Validate → Simulate → Compare → Review**

RoutePulse combines vehicle assignment planning, independent constraint validation, and simulation-based evaluation to support more informed campus transportation decisions.
