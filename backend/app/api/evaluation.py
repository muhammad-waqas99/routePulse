"""POST /api/v1/evaluate — compare baseline and candidate plans.

"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api import deps
from app.evaluation.comparison import compare_runs
from app.evaluation.store import get_evaluation, list_evaluations, save_evaluation
from app.optimizer.fallback import fallback_plan
from app.optimizer.scoring import normalize_objective_weights
from app.optimizer.solve import optimize
from app.schemas.plan import Plan
from app.schemas.scenario import PassengerDemand
from app.simulation.store import save_run, simulate_run
from app.simulation.models import SimulationResult
from app.validation.constraints import validate_plan

router = APIRouter(prefix="/api/v1", tags=["evaluation"])


class EvaluateRequest(BaseModel):
    """Request body for ``POST /api/v1/evaluate``.

    Plans may be supplied inline; when omitted the baseline defaults to the
    original timetable and the candidate defaults to the optimizer's output.
    """

    scenario_id: str
    seed: int = 42
    evaluation_horizon_min: int | None = Field(default=None, gt=0)
    baseline_plan: Plan | None = None
    candidate_plan: Plan | None = None
    demand: list[PassengerDemand] | None = None
    max_extra_trips: int | None = Field(default=None, ge=0)
    time_limit_seconds: int | None = Field(default=None, gt=0)
    objective_weights: dict[str, float] | None = None


class EvaluateResponse(BaseModel):
    """Baseline-vs-candidate comparison."""

    scenario_id: str
    evaluation_id: str | None = None
    created_at: str | None = None
    baseline: SimulationResult | None = None
    candidate: SimulationResult | None = None
    baseline_plan: Plan | None = None
    candidate_plan: Plan | None = None
    comparison: dict
    notes: list[str] = Field(default_factory=list)


class EvaluationRunSummary(BaseModel):
    run_id: str
    feasible: bool
    metrics: dict


class EvaluationSummary(BaseModel):
    evaluation_id: str
    created_at: str
    scenario_id: str
    baseline: EvaluationRunSummary | None = None
    candidate: EvaluationRunSummary | None = None
    notes: list[str] = Field(default_factory=list)


@router.get("/evaluations", response_model=list[EvaluationSummary])
def list_evaluations_endpoint() -> list[EvaluationSummary]:
    return [EvaluationSummary.model_validate(item) for item in list_evaluations()]


@router.get("/evaluations/{evaluation_id}", response_model=EvaluateResponse)
def get_evaluation_endpoint(evaluation_id: str) -> EvaluateResponse:
    result = get_evaluation(evaluation_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"unknown evaluation_id: {evaluation_id}")
    return EvaluateResponse.model_validate(result)


@router.post("/evaluate", response_model=EvaluateResponse)
def evaluate_endpoint(request: EvaluateRequest) -> EvaluateResponse:
    """Simulate both plans against identical inputs and report the difference."""
    network, scenario = deps.planning_inputs(
        request.scenario_id, request.evaluation_horizon_min, request.max_extra_trips,
    )
    demand = deps.resolve_demand(network, request.demand)
    notes: list[str] = []

    baseline_plan = request.baseline_plan or fallback_plan(network, scenario)
    baseline_result = simulate_run(
        network,
        baseline_plan,
        scenario,
        demand=demand,
        seed=request.seed,
        horizon_min=request.evaluation_horizon_min,
    )
    if not baseline_result.feasible:
        notes.append(
            f"Baseline failed validation with {baseline_result.validation.hard_violation_count} "
            f"hard violations. Skipped departures: {baseline_result.metrics.skipped_trips}."
        )

    candidate_plan = request.candidate_plan
    if candidate_plan is None:
        try:
            weights = normalize_objective_weights(request.objective_weights)
            candidate_plan = optimize(
                network,
                scenario,
                time_limit_seconds=request.time_limit_seconds,
                demand=demand,
                objective_weights=weights,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if request.time_limit_seconds is not None:
            notes.append("The time limit bounds search. Validation and final simulation can take additional time.")
        if candidate_plan.solver_status == "BASELINE_RETAINED":
            notes.append("The candidate did not improve the weighted operating objective; the baseline assignment was retained.")
    candidate_validation = validate_plan(
        network, candidate_plan, scenario, demand=demand
    )

    candidate_result: SimulationResult | None = None
    if candidate_validation["feasible"]:
        candidate_result = simulate_run(
            network,
            candidate_plan,
            scenario,
            demand=demand,
            seed=request.seed,
            horizon_min=request.evaluation_horizon_min,
        )
        save_run(candidate_result.model_dump())
    else:
        notes.append(
            "candidate was not simulated: "
            f"{candidate_validation['hard_violation_count']} hard violations"
        )

    save_run(baseline_result.model_dump())
    comparison = compare_runs(baseline_result, candidate_result)
    comparison.setdefault("notes", [])
    comparison["notes"].extend(notes)
    comparison["candidate_validation"] = candidate_validation

    response = EvaluateResponse(
        created_at=datetime.now(timezone.utc).isoformat(),
        scenario_id=request.scenario_id,
        baseline=baseline_result,
        candidate=candidate_result,
        baseline_plan=baseline_plan,
        candidate_plan=candidate_plan,
        comparison=comparison,
        notes=notes,
    )
    response.evaluation_id = save_evaluation(response.model_dump(mode="json"))
    return response
