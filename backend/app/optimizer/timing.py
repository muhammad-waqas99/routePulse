from collections import defaultdict
from time import monotonic

from ortools.sat.python import cp_model

from app.mobility import movement_matrix
from app.schemas.network import Network, Trip
from app.schemas.plan import Plan
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.travel_time import route_duration_min, segment_duration_min


def departure_bounds(trip: Trip, scheduled_min: int, scenario: Scenario) -> tuple[int, int]:
    lower = trip.departure_window_start_min
    delay = scenario.vehicle_delays_min.get(trip.vehicle_id, 0)
    if delay:
        lower = max(lower, min(scheduled_min, trip.planned_departure_min + delay))
    return lower, trip.departure_window_end_min


def optimize_departures(
    network: Network, scenario: Scenario, plan: Plan, demand: list[PassengerDemand],
    weights: dict[str, float], deadline: float,
) -> Plan | None:
    model = cp_model.CpModel()
    routes = network.routes_by_id
    vehicles = network.vehicles_by_id
    canonical = {trip.trip_id: trip for trip in network.trips}
    movements = movement_matrix(network, scenario)
    durations = {key: route_duration_min(route, scenario) for key, route in routes.items()}
    windows = defaultdict(list)
    for route_id, route in routes.items():
        offsets = [0]
        for index in range(len(route.segment_travel_min)):
            offsets.append(offsets[-1] + segment_duration_min(route, index, scenario))
        for group in demand:
            if group.origin_stop_id not in route.stop_ids or group.destination_stop_id not in route.stop_ids:
                continue
            origin = route.stop_ids.index(group.origin_stop_id)
            destination = route.stop_ids.index(group.destination_stop_id)
            if origin >= destination:
                continue
            start = group.arrival_time_min - offsets[origin]
            count = round(group.passenger_count * scenario.demand_multipliers.get(group.origin_stop_id, 1))
            windows[route_id].append((start, start + group.max_wait_min, origin, destination, count))

    times = {}
    last_vehicle = {}
    last_route = {}
    rewards = []
    for job in sorted(plan.assignments + plan.extra_trips, key=lambda item: item.departure_min):
        if monotonic() >= deadline:
            return None
        vehicle = vehicles[job.vehicle_id]
        route = routes[job.route_id]
        trip = canonical.get(job.trip_id)
        lower = upper = job.departure_min
        if trip:
            lower, upper = departure_bounds(trip, job.departure_min, scenario)
        lower = max(lower, vehicle.available_from_min)
        available = min(vehicle.available_until_min, scenario.breakdowns_min.get(job.vehicle_id, vehicle.available_until_min))
        upper = min(upper, available - durations[job.route_id])
        if upper < lower:
            return None
        departure = model.new_int_var(lower, upper, job.trip_id)
        times[job.trip_id] = departure
        previous = last_vehicle.get(job.vehicle_id)
        if previous:
            move = movements.get((routes[previous.route_id].stop_ids[-1], route.stop_ids[0]))
            if not move:
                return None
            gap = durations[previous.route_id] + vehicle.turnaround_min + move.minutes
            model.add(departure >= times[previous.trip_id] + gap)
        if job.route_id in last_route:
            model.add_linear_constraint(
                departure - last_route[job.route_id], route.min_headway_min, route.max_headway_min
            )
        last_route[job.route_id] = departure
        last_vehicle[job.vehicle_id] = job
        if lower == upper:
            continue

        choices = []
        for minute in range(lower, upper + 1):
            loads = [0] * len(route.segment_distance_km)
            gain = 0.0
            for start, end, origin, destination, count in windows[job.route_id]:
                if start <= minute <= end:
                    gain += count * (weights["unserved_passengers"] - (minute - start) * weights["passenger_wait"])
                    for segment in range(origin, destination):
                        loads[segment] += count
            if max(loads, default=0) > vehicle.capacity and minute != job.departure_min:
                continue
            selected = model.new_bool_var("")
            model.add(departure == minute).only_enforce_if(selected)
            choices.append(selected)
            rewards.append(gain * selected)
        model.add_exactly_one(choices)

    model.maximize(sum(rewards))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = min(1.0, max(0.01, deadline - monotonic()))
    solver.parameters.num_search_workers = 1
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    assignments = [
        job.model_copy(update={"departure_min": solver.value(times[job.trip_id])})
        for job in plan.assignments
    ]
    return plan.model_copy(update={"assignments": assignments, "solver_status": "CP_SAT_RETIMED"})
