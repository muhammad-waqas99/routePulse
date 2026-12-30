from fastapi import APIRouter, HTTPException
from pydantic import Field, NonNegativeInt

from app.api import deps
from app.optimizer.recovery import RecoveryResult, recover
from app.schemas.plan import Plan
from app.schemas.planning import PlanningLimits
from app.schemas.scenario import PassengerDemand

router = APIRouter(prefix="/api/v1", tags=["optimization"])


class RecoveryRequest(PlanningLimits):
    scenario_id: str
    plan: Plan
    current_min: NonNegativeInt
    failed_vehicle_ids: list[str] = Field(min_length=1)
    previous_breakdowns_min: dict[str, NonNegativeInt] = Field(default_factory=dict)
    demand: list[PassengerDemand] | None = None
    time_limit_seconds: int = Field(default=3, gt=0)


@router.post("/recover", response_model=RecoveryResult)
def recover_endpoint(request: RecoveryRequest) -> RecoveryResult:
    network, scenario = deps.planning_inputs(
        request.scenario_id, max_extra_trips=request.max_extra_trips, operating_budget=request.operating_budget,
    )
    vehicles = set(request.failed_vehicle_ids) | request.previous_breakdowns_min.keys()
    if not vehicles <= network.vehicles_by_id.keys():
        raise HTTPException(status_code=422, detail="Unknown vehicle in breakdown event")
    scenario = scenario.model_copy(deep=True)
    for vehicle_id, minute in request.previous_breakdowns_min.items():
        if minute > request.current_min and scenario.breakdowns_min.get(vehicle_id) != minute:
            raise HTTPException(status_code=422, detail="Previous breakdown occurs after current_min")
        scenario.breakdowns_min[vehicle_id] = min(minute, scenario.breakdowns_min.get(vehicle_id, minute))
    try:
        return recover(
            network, scenario, request.plan, deps.resolve_demand(network, request.demand),
            request.current_min, request.failed_vehicle_ids, request.time_limit_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
