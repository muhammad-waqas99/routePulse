"""Independent feasibility validator.

``validate_plan()`` does not rely on the optimizer's own feasibility status. It
independently recomputes every hard constraint and returns structured
violations. It checks:

- every scheduled trip has exactly one valid vehicle assignment
- vehicle types match route requirements
- vehicles are available for their assigned trips
- no overlapping trips or insufficient turnaround
- departure times obey their allowed windows
- every segment's passenger load respects vehicle capacity
- connections satisfy the configured transfer buffer
- required service constraints are respected

Runs on the baseline too; pre-existing baseline violations must be reported.

Design notes
------------
* The validator never trusts ``Plan.solver_status`` (or any optimizer flag): it
  only inspects the proposed assignments and the canonical network/scenario.
* It does not mutate its inputs.
* Violations are returned in a deterministic order for identical inputs.
* Passenger-capacity checking needs an explicit passenger allocation. When the
  caller supplies ``demand`` (canonical ``PassengerDemand`` groups) the load on
  *every route segment* is computed with a deterministic boarding/alighting
  policy. When demand is absent the capacity constraint is reported as
  **unverified** rather than being silently assumed to pass.
* Transfer checking needs configured connections. When ``connections`` is
  absent nothing is configured, so transfer validation is inert. When it is
  supplied without a buffer the check is reported unverified.
"""
from __future__ import annotations

from typing import Any, Optional

from app.mobility import apply_closures, movement_matrix
from app.simulation.travel_time import route_duration_min, segment_duration_min
from app.schemas.network import Network, Route, Vehicle
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import PassengerDemand, Scenario

                                                                               
                                      
                                                                               
UNASSIGNED_TRIP = "UNASSIGNED_TRIP"
DUPLICATE_ASSIGNMENT = "DUPLICATE_ASSIGNMENT"
UNKNOWN_TRIP = "UNKNOWN_TRIP"
UNKNOWN_ROUTE = "UNKNOWN_ROUTE"
UNKNOWN_VEHICLE = "UNKNOWN_VEHICLE"
ROUTE_MISMATCH = "ROUTE_MISMATCH"
VEHICLE_TYPE_INCOMPATIBLE = "VEHICLE_TYPE_INCOMPATIBLE"
VEHICLE_UNAVAILABLE = "VEHICLE_UNAVAILABLE"
VEHICLE_AVAILABILITY = "VEHICLE_AVAILABILITY"
INITIAL_STOP_MISMATCH = "INITIAL_STOP_MISMATCH"
DEPARTURE_WINDOW = "DEPARTURE_WINDOW"
VEHICLE_OVERLAP = "VEHICLE_OVERLAP"
INSUFFICIENT_TURNAROUND = "INSUFFICIENT_TURNAROUND"
CAPACITY_EXCEEDED = "CAPACITY_EXCEEDED"
HEADWAY_TOO_SHORT = "HEADWAY_TOO_SHORT"
HEADWAY_EXCEEDED = "HEADWAY_EXCEEDED"
ROUTE_UNCOVERED = "ROUTE_UNCOVERED"
MISSED_CONNECTION = "MISSED_CONNECTION"

                                                                               
CAPACITY_UNVERIFIED = "CAPACITY_UNVERIFIED"
TRANSFER_UNVERIFIED = "TRANSFER_UNVERIFIED"

                                              
_CODE_ORDER = [
    UNASSIGNED_TRIP,
    DUPLICATE_ASSIGNMENT,
    UNKNOWN_TRIP,
    UNKNOWN_ROUTE,
    UNKNOWN_VEHICLE,
    ROUTE_MISMATCH,
    VEHICLE_TYPE_INCOMPATIBLE,
    VEHICLE_UNAVAILABLE,
    VEHICLE_AVAILABILITY,
    INITIAL_STOP_MISMATCH,
    DEPARTURE_WINDOW,
    VEHICLE_OVERLAP,
    INSUFFICIENT_TURNAROUND,
    CAPACITY_EXCEEDED,
    HEADWAY_TOO_SHORT,
    HEADWAY_EXCEEDED,
    ROUTE_UNCOVERED,
    MISSED_CONNECTION,
]
_CODE_RANK = {code: i for i, code in enumerate(_CODE_ORDER)}


def _violation(code: str, **fields: Any) -> dict:
    return {"code": code, **fields}


def _unverified(code: str, reason: str) -> dict:
    return {"code": code, "reason": reason}


def _sort_key(v: dict) -> tuple:
    return (
        _CODE_RANK.get(v.get("code", ""), len(_CODE_ORDER)),
        str(v.get("trip_id", "")),
        str(v.get("vehicle_id", "")),
        str(v.get("route_id", "")),
        int(v.get("segment_index", -1)),
    )


def _resolve(plan: Plan):
    """Yield (assignment, is_extra) pairs for regular assignments + extras."""
    for assignment in plan.assignments:
        yield assignment, False
    for assignment in plan.extra_trips:
        yield assignment, True


def _check_capacity(
    trip_specs: dict[str, tuple[Route, Vehicle, TripAssignment]],
    demand: list[PassengerDemand],
    violations: list[dict],
    scenario: Scenario,
) -> None:
    groups_by_stop: dict[str, list[tuple[int, PassengerDemand]]] = {}
    remaining: dict[int, int] = {}
    for index, group in enumerate(demand):
        count = int(round(
            group.passenger_count
            * scenario.demand_multipliers.get(group.origin_stop_id, 1.0)
        ))
        if count <= 0:
            continue
        remaining[index] = count
        groups_by_stop.setdefault(group.origin_stop_id, []).append((index, group))

    for groups in groups_by_stop.values():
        groups.sort(key=lambda item: (item[1].arrival_time_min, item[1].demand_id))

    visits: list[tuple[float, str, int, Route, Vehicle]] = []
    for trip_id, (route, vehicle, assignment) in trip_specs.items():
        departure = assignment.departure_min
        elapsed = 0.0
        for stop_index, stop_id in enumerate(route.stop_ids):
            elapsed += assignment.stop_holds_min.get(stop_id, 0)
            breakdown = scenario.breakdowns_min.get(vehicle.vehicle_id)
            if breakdown is not None and departure + elapsed >= breakdown:
                break
            visits.append((departure + elapsed, trip_id, stop_index, route, vehicle))
            if stop_index < len(route.segment_travel_min):
                elapsed += segment_duration_min(route, stop_index, scenario)

    visits.sort(key=lambda item: (item[0], item[1], item[2]))
    onboard: dict[str, list[tuple[int, int]]] = {trip_id: [] for trip_id in trip_specs}
    capacity_shortfalls: dict[int, dict] = {}

    for visit_time, trip_id, stop_index, route, vehicle in visits:
        passengers = onboard[trip_id]
        passengers[:] = [item for item in passengers if item[0] != stop_index]
        current_load = sum(count for _destination, count in passengers)
        available_seats = max(0, vehicle.capacity - current_load)
        if stop_index >= len(route.stop_ids) - 1:
            continue

        stop_id = route.stop_ids[stop_index]
        downstream = {
            stop: index for index, stop in enumerate(route.stop_ids[stop_index + 1 :], start=stop_index + 1)
        }
        eligible_groups: list[tuple[int, PassengerDemand, int]] = []
        for group_index, group in groups_by_stop.get(stop_id, []):
            destination_index = downstream.get(group.destination_stop_id)
            if (
                destination_index is not None
                and remaining.get(group_index, 0) > 0
                and group.arrival_time_min <= visit_time
                and visit_time <= group.arrival_time_min + group.max_wait_min
            ):
                eligible_groups.append((group_index, group, destination_index))

        eligible_passengers = sum(remaining[group_index] for group_index, _, _ in eligible_groups)
        if current_load + eligible_passengers > vehicle.capacity:
            for group_index, _, _ in eligible_groups:
                capacity_shortfalls[group_index] = _violation(
                    CAPACITY_EXCEEDED,
                    trip_id=trip_id,
                    route_id=route.route_id,
                    vehicle_id=vehicle.vehicle_id,
                    segment_index=stop_index,
                    actual_load=current_load + eligible_passengers,
                    capacity=vehicle.capacity,
                )

        for group_index, group, destination_index in eligible_groups:
            if available_seats <= 0:
                break
            boarded = min(remaining[group_index], available_seats)
            remaining[group_index] -= boarded
            available_seats -= boarded
            passengers.append((destination_index, boarded))

    findings: dict[tuple[str, int, str], dict] = {}
    for group_index, finding in capacity_shortfalls.items():
        if remaining.get(group_index, 0) <= 0:
            continue
        key = (finding["trip_id"], finding["segment_index"], finding["vehicle_id"])
        current = findings.get(key)
        if current is None or finding["actual_load"] > current["actual_load"]:
            findings[key] = finding
    violations.extend(findings.values())


def _check_transfers(
    connections: list[dict],
    trip_times: dict[str, tuple[float, float]],
    violations: list[dict],
    unverified: list[dict],
) -> None:
    """Check configured transfer buffers between assigned trips.

    ``connections`` entries look like
    ``{"from_trip_id": ..., "to_trip_id": ..., "buffer_min": ...}``. A missed
    connection is ``arrival(from) + buffer > departure(to)``. Trips without an
    assignment, or entries without a buffer, are reported as unverified rather
    than guessed.
    """
    reported_unverified = False
    for conn in connections:
        from_id = conn.get("from_trip_id")
        to_id = conn.get("to_trip_id")
        buffer_min = conn.get("buffer_min")
        if from_id not in trip_times or to_id not in trip_times:
            if not reported_unverified:
                unverified.append(_unverified(
                    TRANSFER_UNVERIFIED,
                    "one or more connection endpoints were not assigned trips",
                ))
                reported_unverified = True
            continue
        if buffer_min is None:
            if not reported_unverified:
                unverified.append(_unverified(
                    TRANSFER_UNVERIFIED,
                    "connection was supplied without a buffer_min value",
                ))
                reported_unverified = True
            continue
        arrival = trip_times[from_id][1]
        departure = trip_times[to_id][0]
        if arrival + buffer_min > departure:
            violations.append(_violation(
                MISSED_CONNECTION,
                from_trip_id=from_id,
                to_trip_id=to_id,
                arrival_min=arrival,
                departure_min=departure,
                buffer_min=buffer_min,
            ))


def validate_plan(
    network: Network,
    plan: Plan,
    scenario: Optional[Scenario] = None,
    demand: Optional[list[PassengerDemand]] = None,
    connections: Optional[list[dict]] = None,
) -> dict:
    """Independently validate ``plan`` against ``network`` (+ ``scenario``).

    Returns ``{feasible, hard_violation_count, violations, unverified_constraints}``.
    ``feasible`` is true only when there are no hard violations *and* no required
    hard constraint was left unverified.
    """
    if scenario is None:
        scenario = Scenario(scenario_id=plan.plan_type)

    network = apply_closures(network, scenario)
    movements = movement_matrix(network, scenario)
    routes = network.routes_by_id
    vehicles = network.vehicles_by_id
    canonical = {t.trip_id: t for t in network.trips}
    unavailable = set(scenario.unavailable_vehicle_ids)

    violations: list[dict] = []
    unverified: list[dict] = []

                                                                              
    if scenario.max_extra_trips is not None and len(plan.extra_trips) > scenario.max_extra_trips:
        violations.append(_violation("EXTRA_TRIP_LIMIT", limit=scenario.max_extra_trips))

    assigned_count: dict[str, int] = {}
    for assignment in plan.assignments:
        assigned_count[assignment.trip_id] = assigned_count.get(assignment.trip_id, 0) + 1

    all_counts = assigned_count.copy()
    for extra in plan.extra_trips:
        if extra.trip_id in canonical:
            violations.append(_violation("RESERVED_TRIP_ID", trip_id=extra.trip_id))
        all_counts[extra.trip_id] = all_counts.get(extra.trip_id, 0) + 1

    for trip_id in sorted(set(plan.unassigned_trip_ids)):
        if trip_id in all_counts or trip_id not in canonical:
            violations.append(_violation("INVALID_UNASSIGNED_TRIP", trip_id=trip_id))

    for trip_id, count in sorted(all_counts.items()):
        if count > 1:
            violations.append(_violation(
                DUPLICATE_ASSIGNMENT, trip_id=trip_id, assignment_count=count,
            ))

    for trip_id, trip in sorted(canonical.items()):
        if assigned_count.get(trip_id, 0) == 0:
            violations.append(_violation(
                UNASSIGNED_TRIP,
                trip_id=trip_id,
                route_id=trip.route_id,
                planned_vehicle_id=trip.vehicle_id,
            ))

                                                                             
    trip_times: dict[str, tuple[float, float]] = {}
    trip_info: dict[str, tuple[Route, Vehicle]] = {}
    assignments = {job.trip_id: job for job in plan.assignments + plan.extra_trips}
    by_vehicle: dict[str, list[tuple[float, float, str]]] = {}

    for assignment, is_extra in _resolve(plan):
        trip = canonical.get(assignment.trip_id)
        if trip is None and not is_extra:
            violations.append(_violation(
                UNKNOWN_TRIP,
                trip_id=assignment.trip_id,
                route_id=assignment.route_id,
                vehicle_id=assignment.vehicle_id,
            ))

        route = routes.get(assignment.route_id)
        vehicle = vehicles.get(assignment.vehicle_id)
        if route is None:
            violations.append(_violation(
                UNKNOWN_ROUTE,
                trip_id=assignment.trip_id,
                route_id=assignment.route_id,
            ))
        if vehicle is None:
            violations.append(_violation(
                UNKNOWN_VEHICLE,
                trip_id=assignment.trip_id,
                vehicle_id=assignment.vehicle_id,
            ))
        if route is None or vehicle is None:
            continue

        if trip is not None and trip.route_id != assignment.route_id:
            violations.append(_violation(
                ROUTE_MISMATCH,
                trip_id=assignment.trip_id,
                route_id=assignment.route_id,
                expected_route_id=trip.route_id,
            ))

        if vehicle.vehicle_type not in route.allowed_vehicle_types:
            violations.append(_violation(
                VEHICLE_TYPE_INCOMPATIBLE,
                trip_id=assignment.trip_id,
                vehicle_id=vehicle.vehicle_id,
                vehicle_type=vehicle.vehicle_type,
                allowed_vehicle_types=list(route.allowed_vehicle_types),
                route_id=route.route_id,
            ))

        if assignment.vehicle_id in unavailable:
            violations.append(_violation(
                VEHICLE_UNAVAILABLE,
                trip_id=assignment.trip_id,
                vehicle_id=vehicle.vehicle_id,
            ))

        holds = assignment.stop_holds_min
        if not holds.keys() <= set(route.stop_ids[1:-1]) or sum(holds.values()) > scenario.max_trip_hold_min:
            violations.append(_violation("INVALID_STOP_HOLD", trip_id=assignment.trip_id))
        duration = route_duration_min(route, scenario) + sum(holds.values())
        departure = float(assignment.departure_min)
        end = departure + duration

        breakdown = scenario.breakdowns_min.get(vehicle.vehicle_id)
        if breakdown is not None and end > breakdown:
            violations.append(_violation(
                "VEHICLE_BREAKDOWN", trip_id=assignment.trip_id,
                vehicle_id=vehicle.vehicle_id, breakdown_min=breakdown,
            ))

        if departure < vehicle.available_from_min or end > vehicle.available_until_min:
            violations.append(_violation(
                VEHICLE_AVAILABILITY,
                trip_id=assignment.trip_id,
                vehicle_id=vehicle.vehicle_id,
                departure_min=assignment.departure_min,
                arrival_min=end,
                available_from_min=vehicle.available_from_min,
                available_until_min=vehicle.available_until_min,
            ))

        if trip is not None and not (
            trip.departure_window_start_min <= departure <= trip.departure_window_end_min
        ):
            violations.append(_violation(
                DEPARTURE_WINDOW,
                trip_id=assignment.trip_id,
                route_id=assignment.route_id,
                departure_min=assignment.departure_min,
                window_start_min=trip.departure_window_start_min,
                window_end_min=trip.departure_window_end_min,
            ))

                                                                          
                                                       
        trip_times.setdefault(assignment.trip_id, (departure, end))
        trip_info.setdefault(assignment.trip_id, (route, vehicle))
        by_vehicle.setdefault(vehicle.vehicle_id, []).append(
            (departure, end, assignment.trip_id)
        )

                                                                             
    planned_cost = 0.0
    cost_known = True
    for vehicle_id, items in by_vehicle.items():
        vehicle = vehicles[vehicle_id]
        items.sort(key=lambda x: (x[0], x[2]))
        for _, _, trip_id in items:
            planned_cost += sum(trip_info[trip_id][0].segment_distance_km) * vehicle.cost_per_km

                                                                        
                                                                              
        first_trip_id = items[0][2]
        first_route = trip_info[first_trip_id][0]
        if first_route.stop_ids and first_route.stop_ids[0] != vehicle.initial_stop_id:
            violations.append(_violation(
                INITIAL_STOP_MISMATCH,
                vehicle_id=vehicle_id,
                trip_id=first_trip_id,
                initial_stop_id=vehicle.initial_stop_id,
                route_start_stop_id=first_route.stop_ids[0],
            ))

        for index, (_, end, trip_id) in enumerate(items):
            staged = assignments[trip_id].stage_to_stop_id
            if staged is None:
                continue
            origin = trip_info[trip_id][0].stop_ids[-1]
            movement = movements.get((origin, staged))
            if not movement or end + vehicle.turnaround_min + movement.minutes > vehicle.available_until_min:
                violations.append(_violation("INVALID_STAGING", trip_id=trip_id, vehicle_id=vehicle_id))
            elif index + 1 < len(items):
                next_origin = trip_info[items[index + 1][2]][0].stop_ids[0]
                if staged != next_origin:
                    violations.append(_violation("STAGING_MISMATCH", trip_id=trip_id, vehicle_id=vehicle_id))
            else:
                planned_cost += movement.distance * vehicle.cost_per_km

        for previous, current in zip(items, items[1:]):
            if current[0] < previous[1]:
                violations.append(_violation(
                    VEHICLE_OVERLAP,
                    vehicle_id=vehicle_id,
                    trip_id=current[2],
                    previous_trip_id=previous[2],
                    previous_end_min=previous[1],
                    departure_min=current[0],
                ))
            elif current[0] < previous[1] + vehicle.turnaround_min:
                violations.append(_violation(
                    INSUFFICIENT_TURNAROUND,
                    vehicle_id=vehicle_id,
                    trip_id=current[2],
                    previous_trip_id=previous[2],
                    previous_end_min=previous[1],
                    departure_min=current[0],
                    turnaround_min=vehicle.turnaround_min,
                ))

                                                                             
            origin = trip_info[previous[2]][0].stop_ids[-1]
            destination = trip_info[current[2]][0].stop_ids[0]
            movement = movements.get((origin, destination))
            if movement is not None:
                planned_cost += movement.distance * vehicle.cost_per_km
            if movement is None:
                cost_known = False
                unverified.append(_unverified("UNKNOWN_REPOSITIONING", f"{origin} to {destination}"))
            elif previous[1] + vehicle.turnaround_min <= current[0] < previous[1] + vehicle.turnaround_min + movement.minutes:
                violations.append(_violation(
                    "INSUFFICIENT_REPOSITIONING", vehicle_id=vehicle_id,
                    trip_id=current[2], previous_trip_id=previous[2],
                    origin_stop_id=origin, destination_stop_id=destination,
                    required_min=movement.minutes,
                    available_min=current[0] - previous[1] - vehicle.turnaround_min,
                ))

    departures_by_route: dict[str, list[tuple[float, str]]] = {}
    for trip_id, (departure, _end) in trip_times.items():
        route, _vehicle = trip_info[trip_id]
        departures_by_route.setdefault(route.route_id, []).append((departure, trip_id))

    for route_id, departures in departures_by_route.items():
        route = routes[route_id]
        departures.sort(key=lambda x: (x[0], x[1]))
        for (d1, t1), (d2, t2) in zip(departures, departures[1:]):
            gap = d2 - d1
            if gap < route.min_headway_min:
                violations.append(_violation(
                    HEADWAY_TOO_SHORT,
                    route_id=route_id,
                    from_trip_id=t1,
                    to_trip_id=t2,
                    actual_headway_min=gap,
                    min_headway_min=route.min_headway_min,
                ))
            if gap > route.max_headway_min:
                violations.append(_violation(
                    HEADWAY_EXCEEDED,
                    route_id=route_id,
                    from_trip_id=t1,
                    to_trip_id=t2,
                    actual_headway_min=gap,
                    max_headway_min=route.max_headway_min,
                ))

    required_routes = {trip.route_id for trip in network.trips}
    served_routes = {
        trip_info[trip_id][0].route_id
        for trip_id in trip_times
        if trip_id in trip_info
    }
    for route_id in sorted(required_routes - served_routes):
        violations.append(_violation(ROUTE_UNCOVERED, route_id=route_id))

                                                                             
    if demand is None:
        unverified.append(_unverified(
            CAPACITY_UNVERIFIED,
            "no passenger demand supplied; segment loads cannot be computed",
        ))
    else:
        capacity_specs = {
            trip_id: (trip_info[trip_id][0], trip_info[trip_id][1], assignments[trip_id])
            for trip_id in trip_times
            if trip_id in trip_info
        }
        _check_capacity(capacity_specs, demand, violations, scenario)

                                                                              
    if connections:
        _check_transfers(connections, trip_times, violations, unverified)

    budget = scenario.operating_budget
    planned_cost = round(planned_cost, 2)
    if cost_known and budget is not None and planned_cost > budget:
        violations.append(_violation(
            "OPERATING_BUDGET_EXCEEDED", planned_cost=planned_cost, operating_budget=budget,
            excess=round(planned_cost - budget, 2),
        ))
    violations.sort(key=_sort_key)
    unverified.sort(key=lambda v: v["code"])

    feasible = len(violations) == 0 and len(unverified) == 0
    return {
        "feasible": feasible,
        "planned_cost": planned_cost if cost_known else None,
        "operating_budget": budget,
        "hard_violation_count": len(violations),
        "violations": violations,
        "unverified_constraints": unverified,
    }
