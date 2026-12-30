"""POST /api/v1/validate — independently validate a proposed plan.

Accepts a scenario ID and a proposed plan, resolves the canonical network and
scenario from ``data/``, runs the independent validator
(:func:`app.validation.constraints.validate_plan`) and returns the structured
report. A validly submitted but infeasible schedule returns HTTP 200 with
``feasible: false``; only an unknown scenario (or malformed request) is an
error.
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api import deps
from app.schemas.metrics import ValidationReport
from app.schemas.plan import Plan
from app.schemas.planning import PlanningLimits
from app.schemas.scenario import PassengerDemand
from app.validation.constraints import validate_plan

router = APIRouter(prefix="/api/v1", tags=["validation"])

class Connection(BaseModel):
    from_trip_id: str
    to_trip_id: str
    buffer_min: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class ValidateRequest(PlanningLimits):
    """Request body for ``POST /api/v1/validate``."""

    scenario_id: str
    plan: Plan
    demand: list[PassengerDemand] | None = None
    connections: list[Connection] | None = None


@router.post("/validate", response_model=ValidationReport)
def validate_endpoint(request: ValidateRequest) -> dict:
    """Validate ``request.plan`` against the scenario and return the report."""
    network, scenario = deps.planning_inputs(
        request.scenario_id, max_extra_trips=request.max_extra_trips, operating_budget=request.operating_budget,
    )
    return validate_plan(
        network,
        request.plan,
        scenario,
        demand=deps.resolve_demand(network, request.demand),
        connections=[connection.model_dump() for connection in request.connections or []],
    )
