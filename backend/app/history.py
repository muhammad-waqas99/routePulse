import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator


@contextmanager
def database() -> Iterator[sqlite3.Connection]:
    root = Path("/tmp") if os.getenv("VERCEL") else Path(__file__).resolve().parents[1]
    path = os.getenv("ROUTEPULSE_HISTORY_PATH") or root / "routepulse.sqlite3"
    with closing(sqlite3.connect(path, timeout=10)) as connection, connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS history ("
            "id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, summary TEXT)"
        )
        yield connection


def save(kind: str, identifier: str, result: dict, limit: int, summary: dict | None = None) -> None:
    payload = json.dumps(result, separators=(",", ":"))
    with database() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO history VALUES (?, ?, ?, ?)",
            (identifier, kind, payload, json.dumps(summary)),
        )
        connection.execute(
            "DELETE FROM history WHERE rowid IN "
            "(SELECT rowid FROM history WHERE kind = ? ORDER BY rowid DESC LIMIT -1 OFFSET ?)",
            (kind, limit),
        )


def get(kind: str, identifier: str) -> dict | None:
    with database() as connection:
        row = connection.execute(
            "SELECT payload FROM history WHERE kind = ? AND id = ?", (kind, identifier)
        ).fetchone()
    return json.loads(row[0]) if row else None


def summaries(kind: str) -> list[dict]:
    with database() as connection:
        rows = connection.execute(
            "SELECT summary FROM history WHERE kind = ? ORDER BY rowid DESC", (kind,)
        )
        return [json.loads(row[0]) for row in rows]


def clear(kind: str) -> None:
    with database() as connection:
        connection.execute("DELETE FROM history WHERE kind = ?", (kind,))
