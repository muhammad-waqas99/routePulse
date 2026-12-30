import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.main import create_app
from app.optimizer.fallback import fallback_plan
from app.schemas.network import Network, Route, Stop, Trip, Vehicle
from app.schemas.scenario import PassengerDemand, Scenario


@pytest.fixture
def network(monkeypatch):
    network = Network(
        stops=[Stop(stop_id=key, name=key, lat=0, lon=0) for key in "AB"],
        routes=[Route(route_id="R", stop_ids=["A", "B"], segment_travel_min=[3], segment_distance_km=[2])],
        vehicles=[
            Vehicle(vehicle_id=key, initial_stop_id="A", capacity=20, turnaround_min=2, cost_per_km=cost)
            for key, cost in [("V1", 20), ("V2", 10)]
        ],
        trips=[
            Trip(trip_id=str(time), route_id="R", vehicle_id="V1", planned_departure_min=time,
                 departure_window_start_min=time, departure_window_end_min=time)
            for time in (60, 75, 90)
        ],
    )
    monkeypatch.setattr(deps, "load_network", lambda: network)
    monkeypatch.setattr(deps, "load_demand", lambda: [])
    return network


@pytest.fixture
def client(network):
    return TestClient(create_app())


def test_budget_counts_empty_travel_and_forces_cheaper_assignments(client, network):
    plan = fallback_plan(network, Scenario(scenario_id="normal"))
    request = {"scenario_id": "normal", "operating_budget": 100}
    report = client.post("/api/v1/validate", json=dict(request, plan=plan.model_dump())).json()
    assert report["planned_cost"] == 200
    assert report["violations"] == [{
        "code": "OPERATING_BUDGET_EXCEEDED", "planned_cost": 200, "operating_budget": 100, "excess": 100,
    }]
    response = client.post("/api/v1/optimize", json=request).json()
    assert response["solver_status"] == "CP_SAT_OPTIMAL"
    assert response["feasible"]
    assert response["validation"]["planned_cost"] == 100
    assert any(job["vehicle_id"] == "V2" for job in response["plan"]["assignments"])


def test_impossible_budget_excludes_candidate_from_evaluation(client):
    response = client.post("/api/v1/evaluate", json={"scenario_id": "normal", "operating_budget": 0}).json()
    assert response["candidate"] is None
    assert not response["comparison"]["candidate_validation"]["feasible"]
    assert response["candidate_plan"]["solver_status"] == "CP_SAT_NO_VALID_PLAN"


def test_configured_budget_cannot_be_relaxed(client, monkeypatch):
    monkeypatch.setattr(deps, "load_scenario", lambda key: Scenario(scenario_id=key, operating_budget=95))
    response = client.post("/api/v1/optimize", json={"scenario_id": "normal", "operating_budget": 200}).json()
    assert response["validation"]["operating_budget"] == 95
    assert not response["feasible"]


@pytest.mark.parametrize("options", [{"operating_budget": -1}, {"solver": "invalid"}, {"time_limit_seconds": 0}])
def test_invalid_options(client, options):
    assert client.post("/api/v1/optimize", json={"scenario_id": "normal", **options}).status_code == 422


def recovery_request(network, minute):
    plan = fallback_plan(network, Scenario(scenario_id="normal"))
    return {"scenario_id": "normal", "plan": plan.model_dump(), "current_min": minute, "failed_vehicle_ids": ["V1"]}


@pytest.mark.parametrize("minute", [61, 70, 75])
def test_recovery_preserves_started_trips(client, network, minute):
    request = recovery_request(network, minute)
    result = client.post("/api/v1/recover", json=request).json()
    assert result["future_feasible"]
    assert result["plan"]["assignments"][0] == request["plan"]["assignments"][0]
    assert result["reassigned_trip_ids"] == ["75", "90"]
    assert result["before"]["skipped_trips"] == 2
    assert result["after"]["skipped_trips"] == 0
    assert result["interrupted_trip_ids"] == (["60"] if minute == 61 else [])
    assert result["validation"]["feasible"] == (minute != 61)


def test_repeated_failure_and_budget_do_not_release_invalid_dispatch(client, network):
    request = recovery_request(network, 61)
    request["operating_budget"] = 5
    assert client.post("/api/v1/recover", json=request).json()["plan"] is None
    request.pop("operating_budget")
    initial = client.post("/api/v1/recover", json=request).json()
    request.update(plan=initial["plan"], previous_breakdowns_min=initial["breakdowns_min"],
                   current_min=80, failed_vehicle_ids=["V2"])
    result = client.post("/api/v1/recover", json=request).json()
    assert not result["future_feasible"]
    assert result["plan"] is None
    assert result["breakdowns_min"] == {"V1": 61, "V2": 80}


def test_recovery_only_cancels_unstarted_extras(client, network):
    request = recovery_request(network, 95)
    request["plan"]["extra_trips"] = [
        {"trip_id": "EX", "vehicle_id": "V1", "route_id": "R", "departure_min": 105}
    ]
    request["failed_vehicle_ids"].append("V2")
    result = client.post("/api/v1/recover", json=request).json()
    assert result["future_feasible"]
    assert result["cancelled_extra_trip_ids"] == ["EX"]
    assert result["plan"]["assignments"] == request["plan"]["assignments"]


def test_reject_unknown_event_or_invalid_input_plan(client, network):
    request = recovery_request(network, 70)
    request["failed_vehicle_ids"] = ["missing"]
    assert client.post("/api/v1/recover", json=request).status_code == 422
    request["failed_vehicle_ids"] = ["V1"]
    request["plan"]["assignments"].pop()
    assert client.post("/api/v1/recover", json=request).status_code == 422


def test_two_terminals_allow_continuous_service(client, network):
    network.routes.append(Route(route_id="return", stop_ids=["B", "A"],
                                segment_travel_min=[3], segment_distance_km=[2]))
    network.trips[1].route_id = "return"
    network.routes[0].max_headway_min = 30
    response = client.post("/api/v1/optimize", json={"scenario_id": "normal", "operating_budget": 60}).json()
    assert response["feasible"]
    assert response["validation"]["planned_cost"] == 60
    assert [job["vehicle_id"] for job in response["plan"]["assignments"]] == ["V2"] * 3


def test_budget_drops_discretionary_extra(client, network, monkeypatch):
    demand = [PassengerDemand(demand_id="late", origin_stop_id="A", destination_stop_id="B",
                              arrival_time_min=81, passenger_count=5, max_wait_min=1)]
    monkeypatch.setattr(deps, "load_demand", lambda: demand)
    request = {"scenario_id": "normal", "operating_budget": 100}
    response = client.post("/api/v1/optimize", json=request).json()
    assert response["feasible"]
    assert response["plan"]["extra_trips"] == []


def test_campus_default_search_and_validation():
    client = TestClient(create_app())
    request = {"scenario_id": "normal", "operating_budget": 100000, "time_limit_seconds": 10}
    response = client.post("/api/v1/optimize", json=request).json()
    assert response["feasible"]
    assert response["solver_status"] in {"CP_SAT_FEASIBLE", "CP_SAT_OPTIMAL"}
    report = client.post("/api/v1/validate", json=dict(request, plan=response["plan"])).json()
    assert report["feasible"]
    assert report["planned_cost"] <= request["operating_budget"]
    assert any(
        job["departure_min"] != trip.planned_departure_min
        for job, trip in zip(sorted(response["plan"]["assignments"], key=lambda job: job["trip_id"]),
                             sorted(deps.load_network().trips, key=lambda trip: trip.trip_id), strict=True)
    )
