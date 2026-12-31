# RoutePulse — Problem Statement & Solution

## 1. Problem Statement

A campus shuttle timetable can list enough seats for the day and still leave riders behind. A bus may arrive after a passenger's wait limit, reach a busy stop with too few seats or finish a trip too far from its next departure. Traffic, road closures and breakdowns can make a previously workable assignment impossible.

**The challenge** is to carry more passengers within the available fleet, timetable and operating budget. Planners need to see which services can run, why a proposed change fails and how much additional coverage costs.

## 2. Our Solution

RoutePulse runs the published timetable and a proposed plan against the same demand and disruption. The planner can adjust departure times within their allowed windows, reassign vehicles, schedule extra departures where permitted and use bounded intermediate holds when enabled. An independent validator checks the result before the dashboard compares service outcomes.

For the supplied campus network, a bus on Route 9 needs 69 minutes to finish service, turn around and return to its origin. Two buses departing every 34 minutes each had only 68 minutes. Alternating 34- and 35-minute departures gives each bus the required time. This correction applies to both plans in the comparison.

## 3. Key Features

### Campus Network Dashboard

- Inspect 40 stops, 10 routes, 25 buses and 200 scheduled trips in **Operations**.
- Select a stop for daily demand and the next scheduled arrival. Buses at the same starting stop share a marker.
- Review capacity alerts for the published service. The dashboard uses a configured fleet snapshot.

### Disruption Scenario Analysis

**Simulation Scenarios** provides ten [configured service days](SCENARIOS.md). They cover regular service, demand surges, an event peak, traffic delays, a closed link, individual and multiple bus outages, a known mid-trip failure, combined disruptions and a ban on extra departures.

### Vehicle Assignment Planning

OR-Tools CP-SAT searches departure times and vehicle assignments. The API can cap additional trips and the operating cost of the full timetable. The planner can place relief departures near overloaded trips and extend service when the gap between buses stays within route limits.

For an unexpected failure, the [recovery API](INTEGRATION.md#7-breakdown-recovery) receives an accepted schedule, failed vehicle IDs and the event time. It preserves past departures and tries to cover future service with reachable vehicles. The caller decides whether to accept the revised plan.

### Constraint Validation

The validator checks trip coverage, vehicle types and availability, departure windows, seats, spacing between departures, turnaround, travel between assignments and configured limits. Missing information can leave checks unverified. The result includes the affected services and reasons.

### Transportation Simulation

The simulator tracks passenger arrivals, boarding, wait deadlines, completed journeys, bus movements and interruptions. It accounts for empty travel and time spent holding riders on board. An infeasible baseline still produces diagnostic results.

### Performance Comparison

**Performance Lab** shows saved evaluations, operational findings and original versus updated assignments. The map can show the same road shape for both plans when only the bus or departure time changes. Stop activity and trip schedules explain how the service changed.

## 4. End-to-End Workflow

```mermaid
flowchart TD
    A[Load network, demand and scenario] --> B[Simulate published timetable]
    A --> C[Generate or accept candidate]
    C --> D{Passes independent validation?}
    D -- No --> E[Return findings and baseline]
    D -- Yes --> F[Simulate proposed service]
    B --> E
    B --> G[Compare service and cost]
    F --> G
    E --> H[Save evaluation for review]
    G --> H
```

The dashboard calls `POST /api/v1/evaluate` for this workflow. A failed candidate has no simulated metrics. The baseline and validation report remain available for diagnosis.

## 5. Technology Stack

| Component | Technology |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Styling | Tailwind CSS |
| Mapping | Leaflet, React Leaflet |
| Charts | Recharts |
| Backend API | FastAPI |
| Data Validation | Pydantic |
| Planning | OR-Tools CP-SAT and a Python greedy planner |
| Simulation | Python discrete-event simulator |
| Evaluation history | SQLite |

## 6. Expected Impact

Planners can compare the benefit of adding service with the cost of operating it. The following local [reference results](SCENARIOS.md#reference-results) use the same normal demand of 4,003 passengers. The limited-service plan permits intermediate holds and prohibits additional trips.

| Metric | Published timetable | Normal candidate | Limited-service candidate |
| --- | ---: | ---: | ---: |
| Completed passenger journeys | 2,911 | 3,769 | 3,420 |
| Unserved passengers | 1,092 | 234 | 583 |
| Average wait among riders who boarded | 12.68 min | 10.33 min | 10.63 min |
| Extra departures | 0 | 23 | 0 |
| Simulated operating cost in model units | 95,833 | 107,304 | 96,042 |

The normal candidate served 858 additional riders at 12.0% higher cost. The limited-service candidate served 509 additional riders at 0.2% higher cost. The latter incurred 154 passenger-minutes of delay for riders already on board. Costs in the table are rounded to whole units.

## 7. Project Outcome

**Observe → Analyze → Plan → Validate → Simulate → Compare**

All ten candidate plans in the reference run passed validation. The original timetables had constraint findings, so the comparison includes the effects of repairing infeasible service. The results describe synthetic scenarios on saved Atlanta road geometry. Live tracking, automated dispatch, passenger transfers and rescue transport for stranded riders are outside this model.

See the [project setup](../README.md#getting-started), [system architecture](architecture.md) and [optimization and validation guide](OPITMIZATION_AND_VALIDATION.md).
