from app.mobility import MovementMatrix
from app.schemas.network import Network
from app.schemas.plan import Plan, TripAssignment
from app.schemas.scenario import Scenario
from app.simulation.travel_time import route_duration_min


def assign_trips(
    network: Network,
    scenario: Scenario,
    departures: dict[str, float],
    loads: dict[str, int],
    extras: list[TripAssignment],
    weights: dict[str, float],
    movements: MovementMatrix,
) -> Plan:
    routes = network.routes_by_id
    vehicles = network.vehicles_by_id
    available = [v for v in network.vehicles if v.vehicle_id not in scenario.unavailable_vehicle_ids]
    last: dict[str, tuple[str, int]] = {}
    plan = Plan(plan_type="optimized", assignments=[])
    scheduled = [
        TripAssignment(trip_id=t.trip_id, vehicle_id=t.vehicle_id, route_id=t.route_id,
                       departure_min=int(departures[t.trip_id]))
        for t in network.trips
    ]
    required = {t.trip_id for t in scheduled}
    for trip in sorted(scheduled + extras, key=lambda t: (t.departure_min, t.trip_id)):
        route = routes[trip.route_id]
        start = trip.departure_min
        end = start + route_duration_min(route, scenario)
        distance = sum(route.segment_distance_km)
        candidates = []
        for vehicle in available:
            if vehicle.vehicle_type not in route.allowed_vehicle_types or end > vehicle.available_until_min:
                continue
            vehicle_id = vehicle.vehicle_id
            if end > scenario.breakdowns_min.get(vehicle_id, vehicle.available_until_min):
                continue
            if vehicle_id not in last and vehicle.initial_stop_id != route.stop_ids[0]:
                continue
            stop, ready = last.get(vehicle_id, (vehicle.initial_stop_id, vehicle.available_from_min))
            movement = movements.get((stop, route.stop_ids[0]))
            if movement is None or ready + movement.minutes > start:
                continue
            shortage = max(0, loads.get(trip.trip_id, 0) - vehicle.capacity)
            cost = (
                (weights["operating_cost"] * vehicle.cost_per_km + weights["vehicle_km"])
                * (distance + movement.distance)
                + weights["deadhead_km"] * movement.distance
                + weights["vehicle_changes"] * bool(trip.vehicle_id and trip.vehicle_id != vehicle_id)
            )
            candidates.append((shortage, cost, vehicle_id))
        if not candidates:
            if trip.trip_id in required:
                plan.unassigned_trip_ids.append(trip.trip_id)
            continue
        vehicle_id = min(candidates)[-1]
        vehicle = vehicles[vehicle_id]
        last[vehicle_id] = route.stop_ids[-1], end + vehicle.turnaround_min
        output = plan.assignments if trip.trip_id in required else plan.extra_trips
        output.append(trip.model_copy(update={"vehicle_id": vehicle_id}))
    if plan.unassigned_trip_ids:
        plan.solver_status = "PARTIAL"
    return plan
