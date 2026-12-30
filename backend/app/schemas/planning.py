from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PlanningLimits(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    operating_budget: float | None = Field(default=None, ge=0)
    max_extra_trips: int | None = Field(default=None, ge=0)


class PlanningOptions(PlanningLimits):
    solver: Literal["greedy", "cp_sat"] = "cp_sat"
    time_limit_seconds: int | None = Field(default=None, gt=0)
    evaluation_horizon_min: int | None = Field(default=None, gt=0)
