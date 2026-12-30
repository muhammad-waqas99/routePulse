from datetime import datetime, timezone
from uuid import uuid4

from app import history


def save_evaluation(result: dict) -> str:
    evaluation_id = f"eval_{uuid4().hex}"
    record = {
        **result,
        "evaluation_id": evaluation_id,
        "created_at": result.get("created_at") or datetime.now(timezone.utc).isoformat(),
    }
    summary = {key: record[key] for key in ("evaluation_id", "scenario_id", "created_at", "notes")}
    for key in ("baseline", "candidate"):
        run = record.get(key)
        summary[key] = {field: run[field] for field in ("run_id", "feasible", "metrics")} if run else None
    history.save("evaluation", evaluation_id, record, 30, summary)
    return evaluation_id


def list_evaluations() -> list[dict]:
    return history.summaries("evaluation")


def get_evaluation(evaluation_id: str) -> dict | None:
    return history.get("evaluation", evaluation_id)


def clear() -> None:
    history.clear("evaluation")
