from uuid import uuid4

from app import history
from app.schemas.network import Network
from app.schemas.plan import Plan
from app.schemas.scenario import PassengerDemand, Scenario
from app.simulation.engine import simulate
from app.simulation.models import SimulationResult


def simulate_run(
    network: Network, plan: Plan, scenario: Scenario,
    demand: list[PassengerDemand] | None, seed: int, horizon_min: int | None,
) -> SimulationResult:
    return simulate(network, plan, scenario, demand=demand, seed=seed, horizon_min=horizon_min,
                    run_id=f"run_{uuid4().hex}")


def save_run(result: dict) -> None:
    history.save("run", result["run_id"], result, 100)


def get_run(run_id: str) -> dict | None:
    return history.get("run", run_id)


def clear() -> None:
    history.clear("run")
