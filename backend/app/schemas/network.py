"""Network schema: stops, routes, vehicles, and scheduled trips.

These models are shared by the optimizer, simulator, validator, API, and
frontend. Related records refer to entities by ID.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, model_validator


class Stop(BaseModel):
    """A shuttle stop where passengers board or alight."""

    stop_id: str
    name: str
    lat: float
    lon: float
                                                                                   
    zone: str | None = None


class Route(BaseModel):
    """An ordered sequence of stops with per-segment travel properties."""

    model_config = ConfigDict(allow_inf_nan=False)

    route_id: str
    stop_ids: list[str] = Field(min_length=2)
                                                     
    segment_travel_min: list[PositiveFloat]
    segment_distance_km: list[NonNegativeFloat]
    allowed_vehicle_types: list[str] = Field(default_factory=lambda: ["shuttle"])
    min_headway_min: int = Field(default=5, ge=0)
    max_headway_min: int = Field(default=20, gt=0)

    @model_validator(mode="after")
    def validate_segments(self) -> Route:
        if not len(self.segment_travel_min) == len(self.segment_distance_km) == len(self.stop_ids) - 1:
            raise ValueError("Each segment needs a duration and a distance")
        if self.max_headway_min < self.min_headway_min:
            raise ValueError("Invalid headway range")
        return self


class Vehicle(BaseModel):
    """A shuttle vehicle with capacity and availability window (minutes from midnight)."""

    vehicle_id: str
    capacity: int = Field(gt=0)
    vehicle_type: str = "shuttle"
    available_from_min: int = 0
    available_until_min: int = 720
    initial_stop_id: str
    turnaround_min: int = Field(default=4, ge=0)
    cost_per_km: NonNegativeFloat = 18.0


class Trip(BaseModel):
    """A scheduled trip on a route assigned to a vehicle."""

    trip_id: str
    route_id: str
    vehicle_id: str
    planned_departure_min: int
    departure_window_start_min: int
    departure_window_end_min: int


class Network(BaseModel):
    """The full campus transport network."""

    stops: list[Stop]
    routes: list[Route]
    vehicles: list[Vehicle]
    trips: list[Trip]

    @model_validator(mode="after")
    def validate_references(self) -> Network:
        stops, routes, vehicles = self.stops_by_id, self.routes_by_id, self.vehicles_by_id
        if len(stops) != len(self.stops) or len(routes) != len(self.routes) or len(vehicles) != len(self.vehicles):
            raise ValueError("Duplicate network ID")
        if len({trip.trip_id for trip in self.trips}) != len(self.trips):
            raise ValueError("Duplicate trip ID")
        if any(stop not in stops for route in self.routes for stop in route.stop_ids):
            raise ValueError("Unknown route stop")
        if any(vehicle.initial_stop_id not in stops for vehicle in self.vehicles):
            raise ValueError("Unknown initial stop")
        for trip in self.trips:
            if trip.route_id not in routes or trip.vehicle_id not in vehicles:
                raise ValueError("Unknown trip reference")
            if not trip.departure_window_start_min <= trip.planned_departure_min <= trip.departure_window_end_min:
                raise ValueError("Scheduled trip outside departure window")
        return self

    @property
    def stops_by_id(self) -> dict[str, Stop]:
        return {s.stop_id: s for s in self.stops}

    @property
    def routes_by_id(self) -> dict[str, Route]:
        return {r.route_id: r for r in self.routes}

    @property
    def vehicles_by_id(self) -> dict[str, Vehicle]:
        return {v.vehicle_id: v for v in self.vehicles}
