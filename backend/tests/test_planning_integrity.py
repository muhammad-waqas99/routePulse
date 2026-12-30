from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.main import create_app
from app.mobility import apply_closures, movement_matrix
from app.optimizer.fallback import fallback_plan
from app.optimizer.solve import optimize
from app.schemas.network import Network, Route, Stop, Trip, Vehicle
from app.schemas.scenario import Scenario
from app.simulation.engine import simulate
from app.simulation.travel_time import route_duration_min
from app.validation.constraints import validate_plan


@pytest.fixture
def network() -> Network:
    return Network(
        stops=[Stop(stop_id=name, name=name, lat=0, lon=0) for name in "ABC"],
        routes=[Route(route_id="R", stop_ids=list("ABC"), segment_travel_min=[1.6, 1.6],
                      segment_distance_km=[1, 2])],
        vehicles=[Vehicle(vehicle_id="V", initial_stop_id="A", capacity=10, turnaround_min=2)],
        trips=[
            Trip(trip_id=str(time), planned_departure_min=time, route_id="R", vehicle_id="V",
                 departure_window_start_min=time - 1, departure_window_end_min=time + 1)
            for time in (60, 70)
        ],
    )


def test_repositioning_boundary(network):
    scenario = Scenario(scenario_id="normal")
    plan = fallback_plan(network, scenario)
    assert route_duration_min(network.routes[0]) == 4
    result = simulate(network, plan, scenario, [])
    assert result.feasible
    assert result.metrics.service_km == 6
    assert result.metrics.deadhead_km == 3
    assert result.metrics.deadhead_min == 4
    assert result.metrics.operating_cost == 9 * 18
    assert result.metrics.vehicle_departures == 2
    plan.assignments[1].departure_min -= 1
    rejected = simulate(network, plan, scenario, [])
    assert not rejected.feasible
    assert rejected.validation.violations[0]["code"] == "INSUFFICIENT_REPOSITIONING"
    assert rejected.metrics.skipped_trips == 1
    assert rejected.metrics.deadhead_km == 0


def test_duplicate_and_contradictory_ids(network):
    plan = fallback_plan(network, Scenario(scenario_id="normal"))
    extra = plan.assignments[0].model_copy(update={"trip_id": "X", "departure_min": 80})
    plan.extra_trips = [extra, extra, plan.assignments[1]]
    plan.unassigned_trip_ids = ["60"]
    codes = {item["code"] for item in validate_plan(network, plan, demand=[])["violations"]}
    assert {"DUPLICATE_ASSIGNMENT", "RESERVED_TRIP_ID", "INVALID_UNASSIGNED_TRIP"} <= codes


def test_closure_detours_and_disconnected_link(network):
    scenario = Scenario(scenario_id="blocked", closed_links=[("A", "B")])
    with pytest.raises(ValueError, match="No detour"):
        apply_closures(network, scenario)
    network.routes.append(Route(route_id="S", stop_ids=["A", "C"],
                                segment_travel_min=[3], segment_distance_km=[4]))
    rerouted = apply_closures(network, scenario)
    assert rerouted.routes[0].segment_travel_min == [5, 1.6]
    assert rerouted.routes[0].segment_distance_km == [6, 2]
    assert movement_matrix(network, scenario)["B", "A"].minutes == 5
    assert network.routes[0].segment_travel_min[0] == 1.6


def test_normal_order_budget_and_validation():
    network = deps.load_network()
    scenario = deps.load_scenario("normal")
    demand = deps.load_demand()
    scenario.max_extra_trips = 2
    weights = {"constraint_violations": 0, "unserved_passengers": 0}
    plan = optimize(network, scenario, demand=demand, objective_weights=weights)
    assert len(plan.extra_trips) <= 2
    assert validate_plan(network, plan, scenario, demand)["feasible"]
    network.routes.reverse()
    assert optimize(network, scenario, demand=demand, objective_weights=weights) == plan
    client = TestClient(create_app())
    request = {"scenario_id": "normal", "plan": plan.model_dump()}
    assert client.post("/api/v1/validate", json=request).json()["feasible"]
    request["connections"] = [{"from_trip_id": "T0001", "to_trip_id": "T0002", "buffer_min": -1}]
    assert client.post("/api/v1/validate", json=request).status_code == 422


def test_history_distinguishes_demand_and_instances(network, monkeypatch):
    monkeypatch.setattr(deps, "load_network", lambda: network)
    client = TestClient(create_app())
    url = "/api/v1/scenarios/normal/run"
    empty = client.post(url, json={"demand": []}).json()["baseline"]
    repeat = client.post(url, json={"demand": []}).json()["baseline"]
    demand = [{"demand_id": "D", "origin_stop_id": "A", "destination_stop_id": "C",
               "arrival_time_min": 59, "passenger_count": 5}]
    loaded = client.post(url, json={"demand": demand}).json()["baseline"]
    assert repeat["run_id"] != empty["run_id"]
    assert empty["input_fingerprint"] == repeat["input_fingerprint"]
    assert empty["input_fingerprint"] != loaded["input_fingerprint"]
    assert client.get("/api/v1/runs/" + empty["run_id"]).json()["metrics"]["total_demand"] == 0
    assert client.post(url, json={"evaluation_horizon_min": 0}).status_code == 422
    demand[0]["origin_stop_id"] = "missing"
    assert client.post(url, json={"demand": demand}).status_code == 422


def test_deployment_scenarios_match():
    deployment = Path(__file__).resolve().parents[1] / "data" / "scenarios"
    source = deployment.parents[2] / "data" / "scenarios"
    assert {p.name: p.read_bytes() for p in source.glob("*.json")} == {
        p.name: p.read_bytes() for p in deployment.glob("*.json")
    }


def test_timed_breakdown_is_respected(network):
    scenario = Scenario(scenario_id="failure", breakdowns_min={"V": 62})
    result = simulate(network, fallback_plan(network, scenario), scenario, [])
    assert not result.feasible
    assert result.metrics.breakdown_count == 1
    assert result.metrics.vehicle_arrivals == 0
    assert result.metrics.skipped_trips == 1
    assert all(issue["code"] == "VEHICLE_BREAKDOWN" for issue in result.validation.violations)


def test_operating_window_and_retention(network, monkeypatch):
    from app import history

    monkeypatch.setattr(deps, "load_network", lambda: network)
    client = TestClient(create_app())
    body = {"scenario_id": "normal", "evaluation_horizon_min": 8, "demand": []}
    response = client.post("/api/v1/evaluate", json=body).json()
    assert response["baseline"]["start_min"] == response["candidate"]["start_min"]
    assert response["candidate"]["horizon_min"] == 8
    assert response["candidate"]["metrics"]["vehicle_departures"] == 1
    for index in range(3):
        history.save("example", str(index), {"index": index}, 2)
    assert history.get("example", "0") is None
    assert history.get("example", "2") == {"index": 2}
