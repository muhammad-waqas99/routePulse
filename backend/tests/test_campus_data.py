import json
from pathlib import Path

from app.api import deps
from app.optimizer.fallback import fallback_plan
from app.validation.constraints import CAPACITY_EXCEEDED, validate_plan


def read_data(relative_path):
    return json.loads((deps.DATA_DIR / relative_path).read_text(encoding="utf-8-sig"))


def test_saved_road_geometry_and_stop_order():
    campus = deps.load_network()
    source = read_data("network/osrm_routes_source.json")["routes"]
    geometry = read_data("network/route_geometry.geojson.json")
    snapped = read_data("network/snapped_stops.json")
    frontend = Path(__file__).resolve().parents[2] / "frontend/src/data/routeGeometry.json"
    assert geometry == json.loads(frontend.read_text(encoding="utf-8"))
    assert geometry.keys() == source.keys() == campus.routes_by_id.keys()
    assert snapped.keys() == campus.stops_by_id.keys()
    assert set(snapped) == {stop for route in campus.routes for stop in route.stop_ids}
    for route in campus.routes:
        road = source[route.route_id]
        points = geometry[route.route_id]
        assert points == road["geometry"]
        assert all(-180 <= lon <= 180 and -90 <= lat <= 90 for lon, lat in points)
        assert len(road["waypoints"]) == len(route.stop_ids)
        position = -1
        for waypoint, stop_id in zip(road["waypoints"], route.stop_ids, strict=True):
            stop = campus.stops_by_id[stop_id]
            assert waypoint["location"] == snapped[stop_id] == [stop.lon, stop.lat]
            position = points.index(snapped[stop_id], position + 1)
        assert points[0] == snapped[route.stop_ids[0]]
        assert position == len(points) - 1
        for leg, distance in zip(road["legs"], route.segment_distance_km, strict=True):
            assert abs(leg["distance_m"] - distance * 1000) <= 0.501


def test_fleet_timetable_and_ridership():
    network = deps.load_network()
    demand = deps.load_demand()
    status = read_data("bus_status.json")
    assert len(status) == len(network.vehicles)
    assert {bus["bus_id"] for bus in status} == network.vehicles_by_id.keys()
    for bus in status:
        vehicle = network.vehicles_by_id[bus["bus_id"]]
        assert bus["capacity"] == vehicle.capacity
        assert bus["current_stop_id"] == vehicle.initial_stop_id
        assert 0 <= bus["onboard"] <= vehicle.capacity
    assert len({group.demand_id for group in demand}) == len(demand)
    paths = {(origin, target) for route in network.routes for index, origin in enumerate(route.stop_ids)
             for target in route.stop_ids[index + 1:]}
    assert all((group.origin_stop_id, group.destination_stop_id) in paths for group in demand)
    for record in read_data("trip_history.json"):
        stops = network.routes_by_id[record["route_id"]].stop_ids
        segment = record["segment_index"]
        assert stops[segment:segment + 2] == [record["from_stop_id"], record["to_stop_id"]]
        assert record["travel_time_sec"] > 0
    for record in read_data("gps/gps_traces.json"):
        route = network.routes_by_id[record["route_id"]]
        assert 0 <= record["segment_index"] < len(route.stop_ids) - 1
        assert any(trip.vehicle_id == record["vehicle_id"] and trip.route_id == route.route_id for trip in network.trips)
    scenario = deps.load_scenario("normal")
    report = validate_plan(network, fallback_plan(network, scenario), scenario, demand)
    assert all(issue["code"] == CAPACITY_EXCEEDED for issue in report["violations"])


def test_deployed_network_and_scenario_references():
    network = deps.load_network()
    scenarios = deps.list_scenarios()
    counts = read_data("network/geography_metadata.json")["counts"]
    assert counts == dict(stops=len(network.stops), routes=len(network.routes), vehicles=len(network.vehicles),
                          trips=len(network.trips), demand_groups=len(deps.load_demand()), scenarios=len(scenarios))
    for scenario in scenarios:
        deps.planning_inputs(scenario.scenario_id)
    for path in deps.DATA_DIR.rglob("*.json"):
        copy = deps.BACKEND_DATA / path.relative_to(deps.DATA_DIR)
        assert path.read_bytes() == copy.read_bytes(), path.name
