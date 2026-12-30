"""Shared data-loading helpers for the API routers.

Loads the canonical network, scenarios, and OD demand from ``data/`` (and, for
demand, the raw synthetic dataset at the repository root). Tests may override the
module-level ``DATA_DIR`` to point at a fixture directory.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from fastapi import HTTPException

from app.mobility import apply_closures, links

from app.schemas.network import Network
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.demand import discover_demand

ROOT_DATA = Path(__file__).resolve().parents[3] / "data"
BACKEND_DATA = Path(__file__).resolve().parents[2] / "data"
DATA_DIR = Path(os.getenv("ROUTEPULSE_DATA_DIR") or (ROOT_DATA if ROOT_DATA.is_dir() else BACKEND_DATA))


def _read_json(path: Path):
                                                                              
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def load_network() -> Network:
    """Load the canonical campus network from ``data/network/campus.json``."""
    path = DATA_DIR / "network" / "campus.json"
    if not path.exists():
        raise FileNotFoundError(f"network file not found: {path}")
    return Network.model_validate(_read_json(path))


def load_scenario(scenario_id: str) -> Scenario:
    """Load a scenario by ID, raising ``KeyError`` when it does not exist."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", scenario_id):
        raise KeyError(scenario_id)
    path = DATA_DIR / "scenarios" / f"{scenario_id}.json"
    if not path.exists():
        raise KeyError(scenario_id)
    scenario = Scenario.model_validate(_read_json(path))
    if scenario.scenario_id != scenario_id:
        raise ValueError("Scenario ID must match its filename")
    return scenario


def list_scenarios() -> list[Scenario]:
    """Load every scenario under ``data/scenarios`` in deterministic order."""
    scenario_dir = DATA_DIR / "scenarios"
    if not scenario_dir.exists():
        return []
    scenarios = [
        Scenario.model_validate(_read_json(path))
        for path in sorted(scenario_dir.glob("*.json"))
    ]
    return scenarios


def load_demand() -> list[PassengerDemand] | None:
    """Load OD demand, or ``None`` when no demand file is available."""
    return discover_demand(DATA_DIR)


def planning_inputs(
    scenario_id: str, horizon: int | None = None, max_extra_trips: int | None = None,
    operating_budget: float | None = None,
) -> tuple[Network, Scenario]:
    try:
        network = load_network()
        scenario = load_scenario(scenario_id)
        if operating_budget is not None:
            cap = scenario.operating_budget
            scenario.operating_budget = operating_budget if cap is None else min(cap, operating_budget)
        if horizon is not None:
            scenario.evaluation_horizon_min = horizon
        if max_extra_trips is not None:
            configured = scenario.max_extra_trips
            scenario.max_extra_trips = min(max_extra_trips, configured) if configured is not None else max_extra_trips
        edges = {frozenset(pair) for route in network.routes for pair in links(route)}
        if any(frozenset(pair) not in edges for pair in scenario.closed_links):
            raise ValueError("Unknown closed link")
        if not set(scenario.demand_multipliers) <= network.stops_by_id.keys():
            raise ValueError("Unknown demand stop")
        if not set(scenario.travel_time_multipliers) <= network.routes_by_id.keys():
            raise ValueError("Unknown travel route")
        affected = set(scenario.unavailable_vehicle_ids) | scenario.vehicle_delays_min.keys() | scenario.breakdowns_min.keys()
        if not affected <= network.vehicles_by_id.keys():
            raise ValueError("Unknown vehicle")
        return apply_closures(network, scenario), scenario
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail="Network data unavailable") from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown scenario") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def resolve_demand(network: Network, supplied: list[PassengerDemand] | None) -> list[PassengerDemand] | None:
    demand = supplied if supplied is not None else load_demand()
    stops = network.stops_by_id
    for group in demand or []:
        if group.origin_stop_id not in stops or group.destination_stop_id not in stops:
            raise HTTPException(status_code=422, detail=f"Unknown stop in {group.demand_id}")
        if group.origin_stop_id == group.destination_stop_id:
            raise HTTPException(status_code=422, detail=f"Identical endpoints in {group.demand_id}")
    return demand
