from collections import defaultdict
from decimal import Decimal
from time import monotonic

from ortools.sat.python import cp_model

from app.mobility import apply_closures, movement_matrix
from app.optimizer.relief import schedule_relief
from app.optimizer.scoring import normalize_objective_weights, score_plan
from app.optimizer.solve import _offset, _ranked_extras, _resolve_departures, optimize
from app.optimizer.staging import active_staging, plan_staging
from app.optimizer.timing import optimize_departures
from app.schemas.network import Network, Vehicle
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.engine import simulate
from app.simulation.travel_time import route_duration_min
from app.validation.constraints import validate_plan


def peak_loads(network: Network, scenario: Scenario, plan: Plan,
               demand: list[PassengerDemand] | None) -> dict[str, int]:
    result = simulate(network, plan, scenario, demand)
    peaks = defaultdict(int)
    for event in result.vehicle_histories:
        if event.trip_id:
            peaks[event.trip_id] = max(peaks[event.trip_id], event.load)
    return peaks


class AssignmentModel:
    def __init__(self, network: Network, scenario: Scenario, seed: Plan,
                 weights: dict[str, float], loads: dict[str, int], now: int | None = None):
        self.model = cp_model.CpModel()
        self.scenario = scenario
        self.routes = network.routes_by_id
        self.vehicles = network.vehicles_by_id
        self.movements = movement_matrix(network, scenario)
        self.weights = weights
        self.now = now
        self.loads = loads
        self.seed = seed
        self.original = {t.trip_id: t.vehicle_id for t in network.trips}
        self.jobs = sorted(seed.assignments + seed.extra_trips, key=lambda t: (t.departure_min, t.trip_id))
        self.staged = active_staging(network, scenario, self.jobs, now) if now is not None else {}
        self.next_departures = {
            job.vehicle_id: job.departure_min for job in reversed(self.jobs)
            if now is not None and job.departure_min >= now
        }
        self.first_jobs = {job.vehicle_id: job.trip_id for job in reversed(self.jobs)}
        self.choices = defaultdict(dict)
        self.active = {}
        self.costs = []
        self.penalties = []
        self.intervals = defaultdict(list)
        self.starts = defaultdict(list)
        self.durations = {key: route_duration_min(route, scenario) for key, route in self.routes.items()}
        terminals = {route.stop_ids[-1] for route in self.routes.values()}
        self.hub = next(iter(terminals)) if len(terminals) == 1 else None
        self.fixed = self.fixed_starts()
        self.pinned = {job.trip_id: key for key, job in self.fixed.items()}
        self.busy = self.occupied_intervals()

    def duration(self, job: TripAssignment) -> int:
        return self.durations[job.route_id] + sum(job.stop_holds_min.values())

    def fixed_starts(self) -> dict[str, TripAssignment]:
        fixed = {}
        if self.hub and len(self.jobs) > 100:
            for job in self.jobs:
                vehicle = self.vehicles[job.vehicle_id]
                if self.first_jobs[job.vehicle_id] != job.trip_id or not self.eligible(job, vehicle):
                    continue
                if vehicle.initial_stop_id == self.routes[job.route_id].stop_ids[0]:
                    fixed[job.vehicle_id] = job
        return fixed

    def occupied_intervals(self) -> dict[str, list[tuple[int, int]]]:
        busy = defaultdict(list)
        if self.fixed and self.now is None and not any(job.stop_holds_min for job in self.jobs):
            for job in self.jobs:
                if job.vehicle_id not in self.fixed or job == self.fixed[job.vehicle_id]:
                    continue
                move = self.movements.get((self.hub, self.routes[job.route_id].stop_ids[0]))
                if move:
                    end = job.departure_min + self.duration(job) + self.vehicles[job.vehicle_id].turnaround_min
                    busy[job.vehicle_id].append((job.departure_min - move.minutes, end))
        return busy

    def add_cost(self, selected: cp_model.IntVar, vehicle: Vehicle, distance: float, empty: bool):
        cost = distance * vehicle.cost_per_km
        self.costs.append(round(cost * 100000) * selected)
        weighted = self.weights["operating_cost"] * cost + self.weights["vehicle_km"] * distance
        if empty:
            weighted += self.weights["deadhead_km"] * distance
        self.penalties.append(weighted * selected)

    def eligible(self, trip: TripAssignment, vehicle: Vehicle) -> bool:
        route = self.routes[trip.route_id]
        start = trip.departure_min
        end = start + self.duration(trip)
        if self.now is not None and start < self.now:
            return vehicle.vehicle_id == trip.vehicle_id
        return (
            vehicle.vehicle_id not in self.scenario.unavailable_vehicle_ids
            and vehicle.vehicle_type in route.allowed_vehicle_types
            and vehicle.available_from_min <= start and end <= vehicle.available_until_min
            and end <= self.scenario.breakdowns_min.get(vehicle.vehicle_id, vehicle.available_until_min)
            and vehicle.capacity >= self.loads.get(trip.trip_id, 0)
        )

    def can_start_move(self, job: TripAssignment, vehicle_id: str, minutes: int) -> bool:
        if self.now is None or not job.departure_min - minutes < self.now <= job.departure_min:
            return True
        origin = self.routes[job.route_id].stop_ids[0]
        return vehicle_id == job.vehicle_id or self.staged.get(vehicle_id) == origin

    def can_reposition(self, trip: TripAssignment, vehicle: Vehicle, preferred: str | None) -> bool:
        vehicle_id = vehicle.vehicle_id
        origin = self.routes[trip.route_id].stop_ids[0]
        if self.now is not None and vehicle_id in self.staged:
            next_time = self.next_departures.get(vehicle_id, trip.departure_min)
            if self.now <= trip.departure_min <= next_time and origin != self.staged[vehicle_id]:
                return False
        if trip.trip_id in self.pinned:
            return self.pinned[trip.trip_id] == vehicle_id
        if vehicle_id not in self.fixed:
            return True
        first = self.fixed[vehicle_id]
        movement = self.movements.get((self.hub, origin))
        if not movement:
            return False
        start = trip.departure_min - movement.minutes
        if first.departure_min + self.duration(first) + vehicle.turnaround_min > start:
            return False
        if self.now is not None:
            return self.can_start_move(trip, vehicle_id, movement.minutes)
        if not trip.vehicle_id or vehicle_id in (preferred, trip.vehicle_id):
            return True
        finish = trip.departure_min + self.duration(trip) + vehicle.turnaround_min
        return not any(start < end and finish > begin for begin, end in self.busy[vehicle_id])

    def add_job(self, trip: TripAssignment, optional: bool, locked: bool = False) -> None:
        route = self.routes[trip.route_id]
        active = self.model.new_bool_var(trip.trip_id)
        self.active[trip.trip_id] = active
        self.model.add_hint(active, int(not optional))
        if not optional:
            self.model.add(active == 1)
        preferred = trip.vehicle_id if self.now is not None else self.original.get(trip.trip_id)
        for vehicle_id, vehicle in self.vehicles.items():
            if locked and vehicle_id != trip.vehicle_id:
                continue
            if not self.eligible(trip, vehicle) or not self.can_reposition(trip, vehicle, preferred):
                continue
            selected = self.model.new_bool_var(f"{trip.trip_id}_{vehicle_id}")
            self.choices[trip.trip_id][vehicle_id] = selected
            self.model.add_hint(selected, int(not optional and vehicle_id == trip.vehicle_id))
            self.add_cost(selected, vehicle, sum(route.segment_distance_km), False)
            if preferred and preferred != vehicle_id:
                self.penalties.append(self.weights["vehicle_changes"] * selected)
            if self.hub:
                self.add_hub_interval(trip, vehicle, selected)
        self.model.add(sum(self.choices[trip.trip_id].values()) == active)

    def add_hub_interval(self, trip: TripAssignment, vehicle: Vehicle, selected: cp_model.IntVar):
        origin = self.routes[trip.route_id].stop_ids[0]
        start = trip.departure_min
        end = start + self.duration(trip) + vehicle.turnaround_min
        vehicle_id = vehicle.vehicle_id
        if vehicle_id in self.fixed:
            if trip.trip_id not in self.pinned:
                movement = self.movements[self.hub, origin]
                self.add_cost(selected, vehicle, movement.distance, True)
                self.intervals[vehicle_id].append((start - movement.minutes, end, selected))
            return
        assigned = trip.vehicle_id == vehicle_id
        initial = self.first_jobs.get(vehicle_id) == trip.trip_id
        alternatives = []
        if vehicle.initial_stop_id == origin:
            first = self.model.new_bool_var("")
            self.model.add_hint(first, int(assigned and initial))
            self.starts[vehicle_id].append(first)
            alternatives.append(first)
            self.intervals[vehicle_id].append(self.model.new_optional_fixed_size_interval_var(
                vehicle.available_from_min, end - vehicle.available_from_min, first, ""
            ))
        movement = self.movements.get((self.hub, origin))
        if movement and start - movement.minutes >= vehicle.available_from_min:
            later = self.model.new_bool_var("")
            self.model.add_hint(later, int(assigned and not initial))
            alternatives.append(later)
            self.intervals[vehicle_id].append(self.model.new_optional_fixed_size_interval_var(
                start - movement.minutes, end - start + movement.minutes, later, ""
            ))
            self.add_cost(later, vehicle, movement.distance, True)
            if not self.can_start_move(trip, vehicle_id, movement.minutes):
                self.model.add(later == 0)
        self.model.add(sum(alternatives) == selected)

    def link_jobs(self, vehicle: Vehicle):
        vehicle_id = vehicle.vehicle_id
        jobs = [job for job in self.jobs if vehicle_id in self.choices[job.trip_id]]
        if vehicle_id in self.staged:
            next_time = self.next_departures.get(vehicle_id)
            failed = self.scenario.breakdowns_min.get(vehicle_id)
            if next_time is None or (failed is not None and failed <= self.now):
                previous = next(job for job in reversed(jobs) if job.departure_min < self.now)
                origin = self.routes[previous.route_id].stop_ids[-1]
                movement = self.movements[origin, self.staged[vehicle_id]]
                self.costs.append(round(movement.distance * vehicle.cost_per_km * 100000))
            else:
                self.model.add(sum(self.choices[job.trip_id][vehicle_id] for job in jobs
                                   if self.now <= job.departure_min <= next_time) >= 1)
        if not jobs:
            return
        if vehicle_id in self.fixed:
            busy = []
            intervals = sorted(self.intervals[vehicle_id], key=lambda item: item[0])
            for index, (start, end, selected) in enumerate(intervals):
                busy = [(finish, choice) for finish, choice in busy if finish > start]
                busy.append((end, selected))
                if index + 1 == len(intervals) or min(finish for finish, _ in busy) <= intervals[index + 1][0]:
                    self.model.add_at_most_one(choice for _, choice in busy)
            return
        if self.hub:
            self.model.add_no_overlap(self.intervals[vehicle_id])
            used = self.model.new_bool_var("")
            self.model.add_hint(used, int(vehicle_id in self.first_jobs))
            self.model.add(sum(self.starts[vehicle_id]) == used)
            self.model.add_max_equality(
                used, [self.choices[t.trip_id][vehicle_id] for t in jobs]
            )
            return
        outgoing = defaultdict(list)
        starts = []
        for index, job in enumerate(jobs):
            incoming = []
            origin = self.routes[job.route_id].stop_ids[0]
            if vehicle.initial_stop_id == origin:
                first = self.model.new_bool_var("")
                starts.append(first)
                incoming.append(first)
            for previous in jobs[:index]:
                stop = self.routes[previous.route_id].stop_ids[-1]
                movement = self.movements.get((stop, origin))
                ready = previous.departure_min + self.duration(previous) + vehicle.turnaround_min
                if not movement or ready + movement.minutes > job.departure_min:
                    continue
                if not self.can_start_move(job, vehicle_id, movement.minutes):
                    continue
                edge = self.model.new_bool_var("")
                incoming.append(edge)
                outgoing[previous.trip_id].append(edge)
                self.add_cost(edge, vehicle, movement.distance, True)
            self.model.add(sum(incoming) == self.choices[job.trip_id][vehicle_id])
        self.model.add_at_most_one(starts)
        for trip_id, edges in outgoing.items():
            self.model.add(sum(edges) <= self.choices[trip_id][vehicle_id])

    def add_optional_services(self, options: list[TripAssignment], demand: list[PassengerDemand]):
        scheduled = defaultdict(list)
        for job in self.jobs:
            scheduled[job.route_id].append(job.departure_min)
        extra_vars = []
        windows = defaultdict(list)
        for job in options:
            route = self.routes[job.route_id]
            times = scheduled[job.route_id]
            if not times or job.trip_id in self.active:
                continue
            gap = min(abs(job.departure_min - time) for time in times)
            if gap < route.min_headway_min or gap > route.max_headway_min:
                continue
            self.add_job(job, True)
            active = self.active[job.trip_id]
            extra_vars.append(active)
            self.jobs.append(job)
            for group_index, group in enumerate(demand):
                if group.origin_stop_id not in route.stop_ids or group.destination_stop_id not in route.stop_ids:
                    continue
                index = route.stop_ids.index(group.origin_stop_id)
                if index >= route.stop_ids.index(group.destination_stop_id):
                    continue
                start = group.arrival_time_min - _offset(route, index, self.scenario)
                end = start + group.max_wait_min
                if start <= job.departure_min <= end and not any(start <= time <= end for time in times):
                    count = round(group.passenger_count * self.scenario.demand_multipliers.get(group.origin_stop_id, 1))
                    windows[group_index, count].append(active)
        for (_, count), services in windows.items():
            served = self.model.new_bool_var("")
            self.model.add_max_equality(served, services)
            self.penalties.append(-self.weights["unserved_passengers"] * count * served)
        limit = self.scenario.max_extra_trips
        if limit is not None:
            self.model.add(sum(extra_vars) + len(self.seed.extra_trips) <= limit)
        self.jobs.sort(key=lambda t: (t.departure_min, t.trip_id))

    def solve(self, seconds: float) -> tuple[Plan | None, str]:
        for vehicle in self.vehicles.values():
            self.link_jobs(vehicle)
        budget = self.scenario.operating_budget
        if budget is not None:
            cents = int(Decimal(str(budget)) * 100)
            if cents < cp_model.INT_MAX // 1000:
                self.model.add(sum(self.costs) <= cents * 1000 + 499)
        self.model.minimize(sum(self.penalties))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(0.01, seconds)
        solver.parameters.num_search_workers = 8
        solver.parameters.random_seed = 42
        status = solver.solve(self.model)
        name = solver.status_name(status)
        if status == cp_model.MODEL_INVALID:
            raise ValueError(self.model.validate())
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return None, name
        result = Plan(plan_type="optimized", assignments=[], solver_status=f"CP_SAT_{name}")
        for job in self.jobs:
            for vehicle_id, choice in self.choices[job.trip_id].items():
                if solver.value(choice):
                    output = result.assignments if job.trip_id in self.original else result.extra_trips
                    output.append(job.model_copy(update={"vehicle_id": vehicle_id}))
        return result, name


def improves_plan(
    network: Network, scenario: Scenario, candidate: Plan, seed: Plan,
    demand: list[PassengerDemand] | None, weights: dict[str, float],
) -> bool:
    if not validate_plan(network, candidate, scenario, demand)["feasible"]:
        return False
    seed_score, details = score_plan(network, scenario, seed, demand, weights)
    if not details["validation"]["feasible"]:
        return True
    return score_plan(network, scenario, candidate, demand, weights)[0] <= seed_score


def plan_services(network: Network, scenario: Scenario, demand: list[PassengerDemand] | None,
                  objective_weights: dict[str, float] | None, seconds: int | None) -> Plan:
    deadline = monotonic() + (seconds or 5)
    weights = normalize_objective_weights(objective_weights)
    network = apply_closures(network, scenario)
    limit = scenario.max_extra_trips
    seed_scenario = scenario.model_copy(update={
        "operating_budget": None, "max_extra_trips": min(1, limit) if limit is not None else 1,
    })
    seed = optimize(network, seed_scenario, demand=demand, objective_weights=weights,
                    time_limit_seconds=seconds)
    if seed.unassigned_trip_ids:
        missing = set(seed.unassigned_trip_ids)
        departures = _resolve_departures(network, scenario)
        missing_jobs = [
            TripAssignment(trip_id=trip.trip_id, route_id=trip.route_id, vehicle_id=trip.vehicle_id,
                           departure_min=int(departures[trip.trip_id]))
            for trip in network.trips if trip.trip_id in missing
        ]
        seed = seed.model_copy(update={"assignments": seed.assignments + missing_jobs, "unassigned_trip_ids": []})
    if seed.extra_trips and scenario.operating_budget is not None:
        scheduled_only = seed.model_copy(update={"extra_trips": []})
        if validate_plan(network, scheduled_only, seed_scenario, demand)["feasible"]:
            seed = scheduled_only
    timed = None
    if demand and monotonic() < deadline:
        timed = optimize_departures(network, seed_scenario, seed, demand, weights, deadline)
        if timed and improves_plan(network, seed_scenario, timed, seed, demand, weights):
            seed = timed
    candidate = seed
    loads = peak_loads(network, scenario, seed, demand)
    if demand and scenario.max_trip_hold_min and monotonic() < deadline:
        report = validate_plan(network, seed, scenario, demand)
        overloaded = {item["trip_id"] for item in report["violations"] if item["code"] == "CAPACITY_EXCEEDED"}
        if overloaded:
            base = timed or seed
            base_loads = loads if base is seed else peak_loads(network, scenario, base, demand)
            relief = schedule_relief(network, scenario, base, demand, overloaded, base_loads, deadline, weights)
            if relief:
                candidate, peaks = relief
                loads = base_loads | peaks
    model = AssignmentModel(network, scenario, candidate, weights, loads)
    for trip in model.jobs:
        model.add_job(trip, False)
    if demand and limit != len(seed.extra_trips) and monotonic() < deadline:
        options = _ranked_extras(network, scenario, candidate, demand, None)
        model.add_optional_services(options[:60], demand)
    plan, status = model.solve(deadline - monotonic())
    if plan:
        plan_staging(network, scenario, plan)
    if plan and improves_plan(network, scenario, plan, seed, demand, weights):
        return plan
    fallback = f"CP_SAT_{status}_FALLBACK"
    if not validate_plan(network, seed, scenario, demand)["feasible"]:
        fallback = "CP_SAT_NO_VALID_PLAN"
    elif seed.plan_type == "optimized":
        plan_staging(network, scenario, seed)
    return seed.model_copy(update={"solver_status": fallback})
