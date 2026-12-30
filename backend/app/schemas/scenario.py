"""Scenario and simulation-input schema.

Includes the records the prediction engine consumes (historical demand, trip
observations, GPS observations, bus status) and the disruption scenarios that
drive experiments.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, NonNegativeInt, PositiveFloat


class PassengerDemand(BaseModel):
    """A group of passengers arriving at an origin stop bound for a destination."""

    demand_id: str = Field(min_length=1)
    origin_stop_id: str
    destination_stop_id: str
    arrival_time_min: int
    passenger_count: int = Field(ge=0)
    max_wait_min: int = Field(default=25, ge=0)
    transfer_allowed: bool = True


class DemandRecord(BaseModel):
    """A historical demand observation used to train the demand forecaster."""

    stop_id: str
    day_type: str = "WEEKDAY"                         
    time_bucket_min: int                                                     
    passengers: int


class TripObservation(BaseModel):
    """A historical segment travel-time observation used to train the ETA model."""

    route_id: str
    segment_index: int
    from_stop_id: str
    to_stop_id: str
    travel_time_sec: float


class GPSObservation(BaseModel):
    """A single GPS sample of a vehicle's position along a route."""

    vehicle_id: str
    timestamp_min: int
    lat: float
    lon: float
    route_id: str
    segment_index: int


class BusStatus(BaseModel):
    """Current state of a bus (position, capacity, availability)."""

    bus_id: str
    current_stop_id: str
    capacity: int
    available: bool
    onboard: int = 0


class Scenario(BaseModel):
    """A disruption scenario with multipliers and unavailability."""

    model_config = ConfigDict(allow_inf_nan=False)

    scenario_id: str
    seed: int = 42
    evaluation_horizon_min: int = Field(default=720, gt=0)
    breakdowns_min: dict[str, NonNegativeInt] = Field(default_factory=dict)
    closed_links: list[tuple[str, str]] = Field(default_factory=list)
    max_trip_hold_min: NonNegativeInt = 0
    operating_budget: NonNegativeFloat | None = None
    max_extra_trips: int | None = Field(default=None, ge=0)
    description: str = ""
    demand_multipliers: dict[str, NonNegativeFloat] = Field(default_factory=dict)
    travel_time_multipliers: dict[str, PositiveFloat] = Field(default_factory=dict)
    unavailable_vehicle_ids: list[str] = Field(default_factory=list)
    vehicle_delays_min: dict[str, NonNegativeInt] = Field(default_factory=dict)
