import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.main import create_app
from app.optimizer.fallback import fallback_plan
from app.optimizer.solve import optimize
from app.schemas.plan import Plan
from app.simulation.engine import simulate
from app.validation.constraints import validate_plan


@pytest.fixture(scope="module")
def campus():
    return deps.load_network(), deps.load_demand()


@pytest.fixture(scope="module")
def limited(campus):
    network, demand = campus
    scenario = deps.load_scenario("limited_service")
    plan = optimize(network, scenario, demand=demand, solver="cp_sat", time_limit_seconds=12)
    return scenario, plan


def test_no_extra_service_stays_within_capacity(campus, limited):
    network, demand = campus
    scenario, plan = limited
    result = simulate(network, plan, scenario, demand)
    assert result.feasible
    assert len(plan.assignments) == len(network.trips)
    assert not plan.extra_trips
    assert result.metrics.skipped_trips == result.metrics.capacity_violations == result.metrics.onboard_overloads == 0
    assert result.metrics.served_passengers > 3000
    assert result.metrics.total_demand == sum(group.passenger_count for group in demand)
    assert result.validation.planned_cost == result.metrics.operating_cost
    held = [job for job in plan.assignments if job.stop_holds_min]
    assert held
    holds = [event for event in result.events if event.event_type == "STOP_HOLD"]
    assert result.metrics.onboard_hold_passenger_min == sum(
        event.load * next(job.stop_holds_min[event.stop_id] for job in held if job.trip_id == event.trip_id)
        for event in holds
    ) > 0
    for job in held:
        assert sum(job.stop_holds_min.values()) <= scenario.max_trip_hold_min
        for stop, minutes in job.stop_holds_min.items():
            visits = [event for event in result.vehicle_histories
                      if event.trip_id == job.trip_id and event.stop_id == stop]
            assert visits[1].time_min - visits[0].time_min == minutes


@pytest.mark.parametrize("holds", [{"S23": 11}, {"S23": 6, "S24": 5}, {"S22": 1}, {"S01": 1}, {"unknown": 2}])
def test_unapproved_stop_holds_fail_validation(campus, holds):
    network, demand = campus
    scenario = deps.load_scenario("limited_service")
    plan = fallback_plan(network, scenario)
    job = next(job for job in plan.assignments if job.route_id == "R06")
    job.stop_holds_min = holds
    report = validate_plan(network, plan, scenario, demand)
    assert "INVALID_STOP_HOLD" in {item["code"] for item in report["violations"]}


def test_capacity_constraint_remains_active_without_holds(campus, limited):
    network, demand = campus
    scenario, plan = limited
    original = plan.model_copy(deep=True)
    for job in original.assignments:
        job.stop_holds_min.clear()
    report = validate_plan(network, original, scenario, demand)
    assert "CAPACITY_EXCEEDED" in {item["code"] for item in report["violations"]}


def test_late_breakdown_uses_committed_staging(campus):
    network, demand = campus
    scenario = deps.load_scenario("normal")
    client = TestClient(create_app())
    response = client.post("/api/v1/optimize", json={"scenario_id": "normal", "time_limit_seconds": 10})
    plan = Plan.model_validate(response.json()["plan"])
    request = dict(scenario_id="normal", current_min=720, failed_vehicle_ids=["BUS10"],
                   plan=plan.model_dump(), time_limit_seconds=10)
    result = client.post("/api/v1/recover", json=request).json()
    assert result["future_feasible"]
    assert result["validation"]["feasible"]
    assert result["before"]["skipped_trips"] > 0
    assert result["after"]["skipped_trips"] == 0
    assert result["after"]["served_passengers"] > result["before"]["served_passengers"]
    recovered = Plan.model_validate(result["plan"])
    past = {job.trip_id: job.vehicle_id for job in plan.assignments if job.departure_min < 720}
    assert past == {job.trip_id: job.vehicle_id for job in recovered.assignments if job.departure_min < 720}
    takeover = next(job for job in recovered.assignments if job.trip_id == "T0070")
    original = simulate(network, plan, scenario, demand)
    assert any(event.event_type == "STAGING_START" and event.vehicle_id == takeover.vehicle_id
               and event.time_min < 720 and event.detail == "S14" for event in original.events)
    assert original.metrics.operating_cost == original.validation.planned_cost
    for job in request["plan"]["assignments"] + request["plan"]["extra_trips"]:
        job["stage_to_stop_id"] = None
    late = client.post("/api/v1/recover", json=request).json()
    assert not late["future_feasible"]
    assert late["plan"] is None
