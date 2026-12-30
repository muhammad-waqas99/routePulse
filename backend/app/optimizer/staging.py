from app.mobility import movement_matrix
from app.schemas.network import Network
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import Scenario
from app.simulation.travel_time import route_duration_min


def ready_times(network: Network, scenario: Scenario, jobs: list[TripAssignment]) -> dict[str, int]:
    durations = {route.route_id: route_duration_min(route, scenario) for route in network.routes}
    vehicles = network.vehicles_by_id
    return {
        job.trip_id: job.departure_min + durations[job.route_id] + sum(job.stop_holds_min.values())
        + vehicles[job.vehicle_id].turnaround_min
        for job in jobs
    }


def plan_staging(network: Network, scenario: Scenario, plan: Plan, now: int | None = None) -> Plan:
    routes = network.routes_by_id
    ready = ready_times(network, scenario, plan.assignments + plan.extra_trips)
    movements = movement_matrix(network, scenario)
    previous: dict[str, TripAssignment] = {}
    last_departure: dict[str, int] = {}
    for job in sorted(plan.assignments + plan.extra_trips, key=lambda item: item.departure_min):
        if now is None or ready[job.trip_id] >= now:
            job.stage_to_stop_id = None
        prior = previous.get(job.vehicle_id)
        origin = routes[job.route_id].stop_ids[0]
        if prior and (now is None or ready[prior.trip_id] >= now):
            route = routes[prior.route_id]
            movement = movements.get((route.stop_ids[-1], origin))
            if movement and movement.minutes and ready[prior.trip_id] + movement.minutes <= last_departure.get(origin, -1):
                prior.stage_to_stop_id = origin
        previous[job.vehicle_id] = job
        last_departure[origin] = job.departure_min
    return plan


def active_staging(
    network: Network, scenario: Scenario, jobs: list[TripAssignment], now: int,
) -> dict[str, str]:
    ready = ready_times(network, scenario, jobs)
    staged = {}
    for job in jobs:
        if job.departure_min >= now:
            break
        staged.pop(job.vehicle_id, None)
        if job.stage_to_stop_id and ready[job.trip_id] < now:
            staged[job.vehicle_id] = job.stage_to_stop_id
    return staged
