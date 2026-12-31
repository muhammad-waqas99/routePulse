from time import monotonic

from app.mobility import movement_matrix
from app.optimizer.model import assign_trips
from app.optimizer.solve import _peak_trip_loads
from app.schemas.network import Network
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import PassengerDemand, Scenario
from app.validation.constraints import CAPACITY_EXCEEDED, validate_plan


def reinforce_overloads(
    network: Network, scenario: Scenario, seed: Plan, demand: list[PassengerDemand],
    weights: dict[str, float], deadline: float,
) -> Plan:
    if seed.unassigned_trip_ids or len(seed.assignments) != len(network.trips):
        return seed
    departures = {job.trip_id: job.departure_min for job in seed.assignments}
    routes = network.routes_by_id
    movements = movement_matrix(network, scenario)
    current = seed
    report = validate_plan(network, current, scenario, demand)
    while not report["feasible"] and monotonic() < deadline:
        if scenario.max_extra_trips is not None and len(current.extra_trips) >= scenario.max_extra_trips:
            break
        overloaded = {item["trip_id"] for item in report["violations"] if item["code"] == CAPACITY_EXCEEDED}
        jobs = current.assignments + current.extra_trips
        best = current
        best_report = report
        for job in jobs:
            if job.trip_id not in overloaded:
                continue
            route = routes[job.route_id]
            gap = route.min_headway_min
            shifts = (direction * minute for minute in range(max(1, gap), route.max_headway_min + 1)
                      for direction in (-1, 1))
            for shift in shifts:
                if monotonic() >= deadline:
                    return best
                departure = job.departure_min + shift
                if any(other.route_id == job.route_id and abs(other.departure_min - departure) < gap for other in jobs):
                    continue
                extra = TripAssignment(trip_id=f"OPT_{job.route_id}_{departure}", route_id=job.route_id,
                                       vehicle_id="", departure_min=departure)
                extras = current.extra_trips + [extra]
                loads = _peak_trip_loads(network, departures, demand, scenario, extras)
                trial = assign_trips(network, scenario, departures, loads, extras, weights, movements)
                if trial.unassigned_trip_ids or len(trial.extra_trips) != len(extras):
                    continue
                checked = validate_plan(network, trial, scenario, demand)
                if checked["hard_violation_count"] < best_report["hard_violation_count"]:
                    best, best_report = trial, checked
                    break
            if best is not current:
                break
        if best is current:
            break
        current, report = best, best_report
    return current
