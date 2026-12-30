from collections import defaultdict
from time import monotonic

from ortools.sat.python import cp_model

from app.mobility import movement_matrix
from app.optimizer.timing import departure_bounds
from app.schemas.network import Network, Route
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.travel_time import route_duration_min, segment_duration_min


def schedule_relief(
    network: Network, scenario: Scenario, plan: Plan, demand: list[PassengerDemand],
    overloaded: set[str], peaks: dict[str, int], deadline: float, weights: dict[str, float],
) -> tuple[Plan, dict[str, int]] | None:
    canonical = {trip.trip_id: trip for trip in network.trips}
    routes = network.routes_by_id
    model = cp_model.CpModel()
    services = defaultdict(list)
    for job in plan.assignments + plan.extra_trips:
        services[job.route_id].append(job)
    fleet = [vehicle for vehicle in network.vehicles if vehicle.vehicle_id not in scenario.unavailable_vehicle_ids]
    capacities = sorted({vehicle.capacity for vehicle in fleet})
    if not capacities:
        return None
    largest = [vehicle for vehicle in fleet if vehicle.capacity == capacities[-1]]
    threshold = capacities[-2] if len(capacities) > 1 else 0
    competing = {key for key, load in peaks.items() if load > threshold}
    targets_by_id = overloaded | competing
    intervals = []
    movements = movement_matrix(network, scenario)
    terminals = {route.stop_ids[-1] for route in network.routes}
    times = {}
    scores = []
    loads = {}
    for route_id, jobs in services.items():
        if monotonic() >= deadline:
            return None
        jobs.sort(key=lambda job: job.departure_min)
        targets = [i for i, job in enumerate(jobs) if job.trip_id in targets_by_id]
        if not targets:
            continue
        route = routes[route_id]
        capacity = max((bus.capacity for bus in fleet if bus.vehicle_type in route.allowed_vehicle_types), default=0)
        bounds = {}
        previous = None
        for index, job in enumerate(jobs):
            trip = canonical.get(job.trip_id)
            lower = upper = job.departure_min
            hold_limit = 0
            if trip and any(target - 2 <= index <= target + 1 for target in targets):
                lower, upper = departure_bounds(trip, job.departure_min, scenario)
                if any(target - 2 <= index < target and jobs[target].trip_id in overloaded for target in targets):
                    hold_limit = scenario.max_trip_hold_min
            departure = model.new_int_var(lower, upper, job.trip_id)
            visits = [departure]
            for _ in route.stop_ids[1:-1]:
                visit = model.new_int_var(lower, upper + hold_limit, "")
                model.add(visit >= visits[-1])
                visits.append(visit)
            model.add(visits[-1] - departure <= hold_limit)
            scores.append(-10 * (visits[-1] - departure))
            if previous:
                model.add_linear_constraint(departure - previous[0], route.min_headway_min, route.max_headway_min)
                for earlier, later in zip(previous[1:], visits[1:]):
                    model.add(later >= earlier + route.min_headway_min)
            previous = visits
            times[job.trip_id] = visits
            bounds[job.trip_id] = (lower, upper + hold_limit)
        add_boardings(model, route, jobs, demand, scenario, times, bounds, loads, scores, weights)
        for job in jobs:
            peak = model.new_int_var(0, capacity, "")
            model.add_max_equality(peak, [sum(segment) for segment in loads[job.trip_id]])
            if len(terminals) == 1:
                required = model.new_bool_var("")
                model.add(peak <= threshold).only_enforce_if(~required)
                model.add(peak > threshold).only_enforce_if(required)
                move = movements.get((next(iter(terminals)), route.stop_ids[0]))
                visits = times[job.trip_id]
                travel = move.minutes if move and job != jobs[0] else 0
                duration = route_duration_min(route, scenario) + min(bus.turnaround_min for bus in largest)
                start = visits[0] - travel
                end = visits[-1] + duration
                length = model.new_int_var(0, scenario.max_trip_hold_min + duration + travel, "")
                intervals.append(model.new_optional_interval_var(start, length, end, required, ""))
    if intervals:
        model.add_cumulative(intervals, [1] * len(intervals), len(largest))
    if monotonic() >= deadline:
        return None
    model.maximize(sum(scores))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = max(0.01, min(1, deadline - monotonic()))
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    peaks = {
        trip_id: max(solver.value(sum(items)) for items in segments)
        for trip_id, segments in loads.items()
    }
    return apply_holds(plan, network, solver, times), peaks


def apply_holds(plan: Plan, network: Network, solver: cp_model.CpSolver, times: dict) -> Plan:
    routes = network.routes_by_id
    updated = []
    for job in plan.assignments:
        if job.trip_id in times:
            visits = [solver.value(time) for time in times[job.trip_id]]
            holds = {
                stop: current - prior
                for stop, current, prior in zip(routes[job.route_id].stop_ids[1:-1], visits[1:], visits)
                if current > prior
            }
            job = job.model_copy(update={"departure_min": visits[0], "stop_holds_min": holds})
        updated.append(job)
    return plan.model_copy(update={"assignments": updated})


def add_boardings(
    model: cp_model.CpModel, route: Route, jobs: list[TripAssignment], demand: list[PassengerDemand],
    scenario: Scenario, times: dict, bounds: dict, loads: dict, scores: list, weights: dict[str, float],
) -> None:
    offsets = [0]
    for index in range(len(route.segment_travel_min)):
        offsets.append(offsets[-1] + segment_duration_min(route, index, scenario))
    for job in jobs:
        loads[job.trip_id] = [[] for _ in route.segment_travel_min]
    for group in demand:
        if group.origin_stop_id not in route.stop_ids or group.destination_stop_id not in route.stop_ids:
            continue
        origin = route.stop_ids.index(group.origin_stop_id)
        destination = route.stop_ids.index(group.destination_stop_id)
        if origin >= destination:
            continue
        count = round(group.passenger_count * scenario.demand_multipliers.get(group.origin_stop_id, 1))
        start = group.arrival_time_min - offsets[origin]
        end = start + group.max_wait_min
        window = cp_model.Domain(start, end)
        earlier = []
        for job in jobs:
            lower, upper = bounds[job.trip_id]
            if upper < start or lower > end:
                continue
            visit = times[job.trip_id][origin]
            eligible = model.new_bool_var("")
            model.add_linear_expression_in_domain(visit, window).only_enforce_if(eligible)
            model.add_linear_expression_in_domain(visit, window.complement()).only_enforce_if(~eligible)
            board = model.new_bool_var("")
            model.add_bool_and([eligible, *(~prior for prior in earlier)]).only_enforce_if(board)
            model.add_bool_or([~eligible, *earlier, board])
            earlier.append(eligible)
            wait = model.new_int_var(0, group.max_wait_min, "")
            model.add(wait == visit - start).only_enforce_if(board)
            model.add(wait == 0).only_enforce_if(~board)
            scores.append(count * (weights["unserved_passengers"] * board - weights["passenger_wait"] * wait))
            for segment in range(origin, destination):
                loads[job.trip_id][segment].append(count * board)
