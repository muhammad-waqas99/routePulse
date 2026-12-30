from __future__ import annotations

import math

from app.schemas.network import Network
from app.schemas.plan import Plan
from app.schemas.scenario import PassengerDemand, Scenario


DEFAULT_OBJECTIVE_WEIGHTS = {
    "operating_cost": 1.0,
    "vehicle_km": 1.0,
    "deadhead_km": 1.0,
    "vehicle_changes": 500.0,
    "unassigned_services": 100_000.0,
    "passenger_wait": 1.0,
    "unserved_passengers": 100.0,
    "constraint_violations": 250_000.0,
}

_WEIGHT_ALIASES = {
    "cost": "operating_cost",
    "distance": "vehicle_km",
    "deadhead_distance": "deadhead_km",
    "deadhead_distance_km": "deadhead_km",
    "repositioning_distance": "deadhead_km",
    "unnecessary_vehicle_changes": "vehicle_changes",
    "unassigned_services": "unassigned_services",
    "wait": "passenger_wait",
    "passenger_wait_min": "passenger_wait",
    "unserved": "unserved_passengers",
    "constraints": "constraint_violations",
}


def normalize_objective_weights(weights: dict[str, float] | None = None) -> dict[str, float]:
    normalized = dict(DEFAULT_OBJECTIVE_WEIGHTS)
    for raw_key, raw_value in (weights or {}).items():
        key = _WEIGHT_ALIASES.get(raw_key, raw_key)
        if key not in normalized:
            raise ValueError(f"unsupported objective weight: {raw_key}")
        value = float(raw_value)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"objective weight '{raw_key}' must be a finite non-negative number")
        normalized[key] = value
    return normalized


def score_plan(
    network: Network,
    scenario: Scenario,
    plan: Plan,
    demand: list[PassengerDemand] | None,
    weights: dict[str, float],
) -> tuple[float, dict]:
    from app.simulation.engine import DiscreteEventSimulator

    result = DiscreteEventSimulator(network, plan, scenario, demand=demand, record_events=False).run()
    validation = result.validation.model_dump()
    metrics = result.metrics
    assigned_ids = {assignment.trip_id for assignment in plan.assignments}
    expected_ids = {trip.trip_id for trip in network.trips}
    unassigned_count = len(expected_ids - assigned_ids)
    unassigned_count = max(unassigned_count, len(plan.unassigned_trip_ids))
    canonical = {trip.trip_id: trip for trip in network.trips}
    vehicle_changes = sum(
        1
        for assignment in plan.assignments
        if assignment.trip_id in canonical
        and assignment.vehicle_id != canonical[assignment.trip_id].vehicle_id
    )

    passenger_wait = metrics.avg_wait_min * metrics.served_passengers
    score = (
        weights["operating_cost"] * metrics.operating_cost
        + weights["vehicle_km"] * metrics.vehicle_km
        + weights["deadhead_km"] * metrics.deadhead_km
        + weights["vehicle_changes"] * vehicle_changes
        + weights["unassigned_services"] * unassigned_count
        + weights["passenger_wait"] * passenger_wait
        + weights["unserved_passengers"] * metrics.unserved_passengers
        + weights["constraint_violations"] * validation["hard_violation_count"]
        + weights["constraint_violations"] * len(validation["unverified_constraints"])
    )
    return score, {
        "validation": validation,
        "metrics": metrics.model_dump(),
        "deadhead_distance_km": metrics.deadhead_km,
        "vehicle_changes": vehicle_changes,
        "unassigned_services": unassigned_count,
    }
