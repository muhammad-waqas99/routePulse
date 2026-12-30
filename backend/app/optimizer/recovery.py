from time import monotonic

from pydantic import BaseModel, Field

from app.optimizer.cp_sat import AssignmentModel, peak_loads
from app.optimizer.staging import plan_staging
from app.optimizer.scoring import normalize_objective_weights
from app.schemas.metrics import Metrics, ValidationReport
from app.schemas.network import Network
from app.schemas.plan import Plan
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.engine import simulate
from app.simulation.travel_time import route_duration_min
from app.validation.constraints import validate_plan


class RecoveryResult(BaseModel):
    solver_status: str
    future_feasible: bool = False
    plan: Plan | None = None
    breakdowns_min: dict[str, int]
    interrupted_trip_ids: list[str]
    reassigned_trip_ids: list[str] = Field(default_factory=list)
    cancelled_extra_trip_ids: list[str] = Field(default_factory=list)
    before: Metrics
    after: Metrics | None = None
    validation: ValidationReport | None = None


def recover(
    network: Network, scenario: Scenario, plan: Plan, demand: list[PassengerDemand] | None,
    current_min: int, failed_vehicle_ids: list[str], seconds: int,
) -> RecoveryResult:
    deadline = monotonic() + seconds
    jobs = plan.assignments + plan.extra_trips
    routes = network.routes_by_id
    failures = scenario.breakdowns_min.copy()
    for vehicle_id in failed_vehicle_ids:
        failures[vehicle_id] = min(current_min, failures.get(vehicle_id, current_min))
    disrupted = scenario.model_copy(update={"breakdowns_min": failures})
    interrupted = [
        job.trip_id for job in jobs
        if job.route_id in routes and job.vehicle_id in failures
        and job.departure_min < failures[job.vehicle_id] <= current_min
        and job.departure_min + route_duration_min(routes[job.route_id], scenario)
        + sum(job.stop_holds_min.values()) > failures[job.vehicle_id]
    ]

    previous = scenario.model_copy(update={"operating_budget": None})
    report = validate_plan(network, plan, previous, demand)
    if not valid_remaining_service(report, interrupted):
        raise ValueError("The submitted plan must be valid before the new breakdown")
    before = simulate(network, plan, disrupted, demand)
    result = RecoveryResult(
        solver_status="CP_SAT_UNKNOWN", breakdowns_min=failures,
        interrupted_trip_ids=interrupted, before=before.metrics,
    )
    weights = normalize_objective_weights({"vehicle_changes": 100000})
    loads = peak_loads(network, previous, plan, demand)
    for preserve_healthy in (True, False):
        if monotonic() >= deadline:
            break
        result.validation = None
        model = AssignmentModel(network, disrupted, plan, weights, loads, now=current_min)
        for job in model.jobs:
            fixed = preserve_healthy and job.vehicle_id not in failures
            optional = (
                not preserve_healthy and job.trip_id not in model.original
                and job.departure_min >= current_min and job.trip_id not in model.pinned
            )
            model.add_job(job, optional, locked=fixed)
            if optional:
                model.penalties.append(-weights["vehicle_changes"] * (len(jobs) + 1) * model.active[job.trip_id])
        candidate, status = model.solve(deadline - monotonic())
        result.solver_status = f"CP_SAT_{status}"
        if not candidate:
            continue
        plan_staging(network, disrupted, candidate, current_min)
        after = simulate(network, candidate, disrupted, demand)
        result.validation = after.validation
        if not valid_remaining_service(after.validation.model_dump(), interrupted):
            result.solver_status = "CP_SAT_NO_VALID_PLAN"
            continue
        original = {job.trip_id: job.vehicle_id for job in jobs}
        result.reassigned_trip_ids = [
            job.trip_id for job in candidate.assignments + candidate.extra_trips
            if job.vehicle_id != original[job.trip_id]
        ]
        retained = {job.trip_id for job in candidate.extra_trips}
        result.cancelled_extra_trip_ids = [job.trip_id for job in plan.extra_trips if job.trip_id not in retained]
        result.future_feasible = True
        result.plan = candidate
        result.after = after.metrics
        break
    return result


def valid_remaining_service(report: dict, interrupted: list[str]) -> bool:
    return not report["unverified_constraints"] and all(
        item["code"] == "VEHICLE_BREAKDOWN" and item["trip_id"] in interrupted
        for item in report["violations"]
    )
