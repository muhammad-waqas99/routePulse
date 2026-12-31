from __future__ import annotations

from time import monotonic
from typing import Optional

from app.mobility import apply_closures, movement_matrix
from app.optimizer.model import assign_trips
from app.optimizer.fallback import fallback_plan
from app.optimizer.scoring import normalize_objective_weights, score_plan
from app.prediction.predictor import PredictionOutput
from app.schemas.network import Network, Route
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.travel_time import segment_duration_min, window_start
from app.validation.constraints import CAPACITY_EXCEEDED, validate_plan


def _offset(route: Route, index: int, scenario: Scenario) -> int:
    return sum(segment_duration_min(route, i, scenario) for i in range(index))


def _peak_trip_loads(
    network: Network,
    departures: dict[str, float],
    demand: Optional[list[PassengerDemand]],
    scenario: Scenario,
    extras: list[TripAssignment] | None = None,
) -> dict[str, int]:
    if not demand:
        return {}

    routes = network.routes_by_id
    trip_specs = [
        (trip.trip_id, trip.route_id, departures[trip.trip_id])
        for trip in network.trips
    ]
    trip_specs.extend((trip.trip_id, trip.route_id, trip.departure_min) for trip in extras or [])
    segment_loads = {
        trip_id: [0] * max(0, len(routes[route_id].stop_ids) - 1)
        for trip_id, route_id, _departure in trip_specs
    }
    visits: dict[tuple[str, str], list[tuple[float, str, int, int]]] = {}
    for trip_id, route_id, departure in trip_specs:
        route = routes[route_id]
        for origin, stop_id in enumerate(route.stop_ids[:-1]):
            board_time = departure + _offset(route, origin, scenario)
            for destination in range(origin + 1, len(route.stop_ids)):
                pair = (stop_id, route.stop_ids[destination])
                visits.setdefault(pair, []).append((board_time, trip_id, origin, destination))
    for options in visits.values():
        options.sort()
    for group in demand:
        options = visits.get((group.origin_stop_id, group.destination_stop_id), [])
        choice = next((visit for visit in options
                       if group.arrival_time_min <= visit[0] <= group.arrival_time_min + group.max_wait_min), None)
        if choice is None:
            continue
        _, trip_id, origin, destination = choice
        passenger_count = int(round(
            group.passenger_count
            * scenario.demand_multipliers.get(group.origin_stop_id, 1.0)
        ))
        for segment in range(origin, destination):
            segment_loads[trip_id][segment] += passenger_count
    return {
        trip_id: max(loads, default=0)
        for trip_id, loads in segment_loads.items()
    }


def _demand_extra_trips(
    network: Network,
    scenario: Scenario,
    base_assignments: list[TripAssignment],
    demand: Optional[list[PassengerDemand]],
) -> list[TripAssignment]:
    if not demand or not base_assignments:
        return []

    start_min = window_start(network, demand)
    horizon_end = start_min + scenario.evaluation_horizon_min
    extras: list[TripAssignment] = []
    existing_ids = {trip.trip_id for trip in network.trips}

    for route in network.routes:
        route_assignments = sorted(
            (assignment for assignment in base_assignments if assignment.route_id == route.route_id),
            key=lambda assignment: assignment.departure_min,
        )
        if len(route_assignments) < 2:
            continue

        scheduled_departures = [assignment.departure_min for assignment in route_assignments]
        route_stops = {stop_id: index for index, stop_id in enumerate(route.stop_ids)}
        route_demand = sorted(
            (
                group for group in demand
                if group.origin_stop_id in route_stops
                and group.destination_stop_id in route_stops
                and route_stops[group.origin_stop_id] < route_stops[group.destination_stop_id]
                and group.arrival_time_min <= horizon_end
                and round(group.passenger_count * scenario.demand_multipliers.get(group.origin_stop_id, 1.0)) > 0
            ),
            key=lambda group: (group.arrival_time_min, group.demand_id),
        )

        windows = []
        for group in route_demand:
            offset = _offset(route, route_stops[group.origin_stop_id], scenario)
            start = group.arrival_time_min - offset
            count = round(group.passenger_count * scenario.demand_multipliers.get(group.origin_stop_id, 1))
            windows.append((start, start + group.max_wait_min, count))

        for start, end, _ in windows:
            if any(start <= departure <= end for departure in scheduled_departures):
                continue
            options = [
                departure
                for departure in range(max(start_min, start), min(horizon_end, end) + 1)
                if all(abs(departure - scheduled) >= route.min_headway_min for scheduled in scheduled_departures)
            ]
            if not options:
                continue

            uncovered = [(start, end, count) for start, end, count in windows
                         if not any(start <= time <= end for time in scheduled_departures)]

            def benefit(minute: int) -> tuple[int, int]:
                served = sum(count for start, end, count in uncovered if start <= minute <= end)
                return served, -minute

            departure = max(options, key=benefit)
            trip_id = f"OPT_{route.route_id}_{departure}"
            if trip_id in existing_ids:
                continue
            extras.append(TripAssignment(
                trip_id=trip_id,
                route_id=route.route_id,
                vehicle_id="",
                departure_min=departure,
            ))
            existing_ids.add(trip_id)
            scheduled_departures.append(departure)

    return extras


def _capacity_extra_trips(
    network: Network,
    scenario: Scenario,
    assignments: list[TripAssignment],
    demand: Optional[list[PassengerDemand]],
) -> list[TripAssignment]:
    if not demand or not assignments:
        return []

    report = validate_plan(
        network,
        Plan(plan_type="capacity_review", assignments=assignments),
        scenario,
        demand=demand,
    )
    horizon_end = window_start(network, demand) + scenario.evaluation_horizon_min
    assignment_by_trip = {assignment.trip_id: assignment for assignment in assignments}
    routes = network.routes_by_id
    scheduled_by_route: dict[str, list[int]] = {}
    for assignment in assignments:
        scheduled_by_route.setdefault(assignment.route_id, []).append(assignment.departure_min)

    existing_ids = {trip.trip_id for trip in network.trips}
    extras: list[TripAssignment] = []
    for issue in report["violations"]:
        if issue.get("code") != CAPACITY_EXCEEDED:
            continue
        overloaded_trip = assignment_by_trip.get(issue.get("trip_id"))
        if overloaded_trip is None:
            continue
        route = routes.get(overloaded_trip.route_id)
        segment_index = issue.get("segment_index")
        if route is None or not isinstance(segment_index, int) or segment_index >= len(route.stop_ids) - 1:
            continue

        origin_stop_id = route.stop_ids[segment_index]
        downstream = {stop_id: index for index, stop_id in enumerate(route.stop_ids[segment_index + 1 :], start=segment_index + 1)}
        offset = _offset(route, segment_index, scenario)
        base_board_time = overloaded_trip.departure_min + offset
        impacted_groups = [
            group for group in demand
            if group.origin_stop_id == origin_stop_id
            and group.destination_stop_id in downstream
            and group.arrival_time_min <= base_board_time <= group.arrival_time_min + group.max_wait_min
            and round(group.passenger_count * scenario.demand_multipliers.get(group.origin_stop_id, 1.0)) > 0
        ]
        if not impacted_groups:
            continue

        route_departures = scheduled_by_route.setdefault(route.route_id, [])
        departure_choice: int | None = None
        for group in sorted(impacted_groups, key=lambda item: (item.arrival_time_min, item.demand_id)):
            earliest = overloaded_trip.departure_min + route.min_headway_min
            latest = min(
                horizon_end,
                group.arrival_time_min + group.max_wait_min - offset,
            )
            for departure in range(earliest, latest + 1):
                board_time = departure + offset
                if not (group.arrival_time_min <= board_time <= group.arrival_time_min + group.max_wait_min):
                    continue
                if any(abs(departure - existing) < route.min_headway_min for existing in route_departures):
                    continue
                departure_choice = departure
                break
            if departure_choice is not None:
                break

        if departure_choice is None:
            continue
        trip_id = f"OPT_{route.route_id}_{departure_choice}"
        if trip_id in existing_ids:
            continue
        extras.append(TripAssignment(
            trip_id=trip_id,
            route_id=route.route_id,
            vehicle_id="",
            departure_min=departure_choice,
        ))
        existing_ids.add(trip_id)
        route_departures.append(departure_choice)

    return extras


def _resolve_departures(network: Network, scenario: Scenario) -> dict[str, float]:
    """Service departure per trip, stable under scenario vehicle delays.

    Delays are only honoured while they leave the trip inside its own
    departure window *and* leave every consecutive gap on the route within the
    route's headway bounds; otherwise the scheduled time stands.
    """
    delays = scenario.vehicle_delays_min
    departure: dict[str, float] = {}
    for trip in network.trips:
        planned = float(trip.planned_departure_min)
        delayed = planned + delays.get(trip.vehicle_id, 0)
        if trip.departure_window_start_min <= delayed <= trip.departure_window_end_min:
            departure[trip.trip_id] = delayed
        else:
            departure[trip.trip_id] = planned

    for route in network.routes:
        route_trips = [t for t in network.trips if t.route_id == route.route_id]
        route_trips.sort(key=lambda t: (departure[t.trip_id], t.trip_id))
        for previous, current in zip(route_trips, route_trips[1:]):
            gap = departure[current.trip_id] - departure[previous.trip_id]
            if gap < route.min_headway_min or gap > route.max_headway_min:
                for trip in route_trips:
                    departure[trip.trip_id] = float(trip.planned_departure_min)
                break
    return departure


def _ranked_extras(
    network: Network, scenario: Scenario, base: Plan,
    demand: list[PassengerDemand] | None, prediction: PredictionOutput | None,
) -> list[TripAssignment]:
    routes = network.routes_by_id
    scheduled_jobs = base.assignments + base.extra_trips
    proposals = _demand_extra_trips(network, scenario, scheduled_jobs, demand)
    if not demand and prediction:
        for forecast in prediction.stop_forecasts:
            if forecast.crowding_risk != "HIGH":
                continue
            route = next((r for r in sorted(network.routes, key=lambda r: r.route_id)
                          if forecast.stop_id in r.stop_ids), None)
            if route:
                proposals.append(TripAssignment(
                    trip_id=f"X_{forecast.stop_id}_{forecast.time_bucket_min}",
                    route_id=route.route_id, vehicle_id="", departure_min=forecast.time_bucket_min,
                ))
    deadlines = {}
    for route in network.routes:
        offsets = {stop: _offset(route, i, scenario) for i, stop in enumerate(route.stop_ids)}
        scheduled = [t.departure_min for t in scheduled_jobs if t.route_id == route.route_id]
        windows = []
        for group in demand or []:
            origin, destination = group.origin_stop_id, group.destination_stop_id
            if origin not in offsets or destination not in offsets or offsets[origin] >= offsets[destination]:
                continue
            start = group.arrival_time_min - offsets[origin]
            end = start + group.max_wait_min
            if not any(start <= departure <= end for departure in scheduled):
                count = round(group.passenger_count * scenario.demand_multipliers.get(origin, 1))
                windows.append((start, end, count))
        deadlines[route.route_id] = windows

    def priority(trip: TripAssignment) -> tuple[float, int, str]:
        served = sum(count for start, end, count in deadlines[trip.route_id]
                     if start <= trip.departure_min <= end)
        km = sum(routes[trip.route_id].segment_distance_km)
        return -served / max(km, 0.001), trip.departure_min, trip.trip_id

    return sorted(proposals, key=priority)


def _issues(network: Network, scenario: Scenario, plan: Plan, demand: list[PassengerDemand] | None) -> int:
    return validate_plan(network, plan, scenario, demand)["hard_violation_count"]


def _repair_windows(
    network: Network, scenario: Scenario, plan: Plan,
    demand: list[PassengerDemand] | None, deadline: float,
) -> Plan:
    canonical = {trip.trip_id: trip for trip in network.trips}
    report = validate_plan(network, plan, scenario, demand)
    overloaded = sorted({item["trip_id"] for item in report["violations"]
                         if item["code"] == CAPACITY_EXCEEDED})
    count = report["hard_violation_count"]
    for trip_id in overloaded:
        if trip_id not in canonical:
            continue
        trip = canonical[trip_id]
        window = range(trip.departure_window_start_min, trip.departure_window_end_min + 1)
        for minute in sorted(window, key=lambda time: abs(time - trip.planned_departure_min)):
            if monotonic() >= deadline:
                return plan
            delay = scenario.vehicle_delays_min.get(trip.vehicle_id, 0)
            if delay and minute < trip.planned_departure_min + delay:
                continue
            changes = [
                item.model_copy(update={"departure_min": minute}) if item.trip_id == trip_id else item
                for item in plan.assignments
            ]
            trial = plan.model_copy(update={"assignments": changes})
            issues = _issues(network, scenario, trial, demand)
            if issues < count:
                plan, count = trial, issues
                break
    return plan


def optimize(network: Network, scenario: Scenario,
             prediction: Optional[PredictionOutput] = None,
             time_limit_seconds: Optional[int] = None,
             demand: Optional[list[PassengerDemand]] = None,
             objective_weights: Optional[dict[str, float]] = None,
             solver: str = "greedy") -> Plan:
    if solver == "cp_sat":
        from app.optimizer.cp_sat import plan_services

        return plan_services(network, scenario, demand, objective_weights, time_limit_seconds)
    if solver != "greedy":
        raise ValueError("Unsupported solver")
    deadline = monotonic() + time_limit_seconds if time_limit_seconds else float("inf")
    network = apply_closures(network, scenario)
    weights = normalize_objective_weights(objective_weights)
    departures = _resolve_departures(network, scenario)
    loads = _peak_trip_loads(network, departures, demand, scenario)
    movements = movement_matrix(network, scenario)
    baseline = fallback_plan(network, scenario)

    def assign(extras: list[TripAssignment]) -> Plan:
        return assign_trips(network, scenario, departures, loads, extras, weights, movements)

    def rank(plan: Plan) -> tuple[bool, int, int, float]:
        score, detail = score_plan(network, scenario, plan, demand, weights)
        report = detail["validation"]
        return (not report["feasible"], report["hard_violation_count"],
                len(report["unverified_constraints"]), score)

    base = assign([])
    best = baseline
    best_rank = rank(best)
    base_rank = rank(base)
    if base_rank < best_rank:
        best, best_rank = base, base_rank

    limit = scenario.max_extra_trips
    capacity = _capacity_extra_trips(network, scenario, base.assignments, demand)
    repaired = assign(capacity[:limit])
    current = repaired if _issues(network, scenario, repaired, demand) < base_rank[1] else base
    current = _repair_windows(network, scenario, current, demand, deadline)
    departures.update({trip.trip_id: trip.departure_min for trip in current.assignments})
    extras = current.extra_trips.copy()
    current_rank = rank(current)
    if current_rank < best_rank:
        best, best_rank = current, current_rank

    if limit != len(extras) and monotonic() < deadline:
        proposals = _ranked_extras(network, scenario, current, demand, prediction)
        for trip in proposals:
            if monotonic() >= deadline or len(extras) == limit:
                break
            trial = assign(extras + [trip])
            if trial.unassigned_trip_ids or len(trial.extra_trips) != len(extras) + 1:
                continue
            if _issues(network, scenario, trial, demand) > current_rank[1]:
                continue
            extras.append(trip)
            current = trial
            current_rank = rank(current)
            if current_rank < best_rank:
                best, best_rank = current, current_rank
    if best_rank[1] and best is not baseline and best.solver_status == "OK":
        best.solver_status = "INFEASIBLE"
    if best is baseline:
        return baseline.model_copy(update={"plan_type": "optimized", "solver_status": "BASELINE_RETAINED"})
    return best
