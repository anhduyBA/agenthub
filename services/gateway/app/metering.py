import sqlite3
from contextlib import closing
from pathlib import Path

from .auth import RunContext


class UsageJournal:
    """Local journal for completed and unresolved provider calls."""

    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS model_calls (
                    request_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    run_type TEXT NOT NULL,
                    rental_id TEXT,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER,
                    completion_tokens INTEGER
                )
            """)

    def start(self, request_id: str, context: RunContext, model: str) -> None:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                """INSERT INTO model_calls (request_id, run_id, run_type, rental_id, model)
                   VALUES (?, ?, ?, ?, ?)""",
                (request_id, context.run_id, context.run_type, context.rental_id, model),
            )

    def record(self, request_id: str, prompt_tokens: int, completion_tokens: int) -> None:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.execute(
                """UPDATE model_calls SET prompt_tokens = ?, completion_tokens = ?
                   WHERE request_id = ?""",
                (prompt_tokens, completion_tokens, request_id),
            )
