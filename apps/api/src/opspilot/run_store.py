"""Local run, job lease, and replayable progress records."""

import json
import os
import sqlite3
import stat
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal
from uuid import uuid4

from pydantic import BaseModel

from .delivery import Analysis, DeliveryStage

type RunStatus = Literal["queued", "running", "completed", "failed"]
type RunError = Literal["scope_denied", "database_unavailable", "analysis_failed"]

_LEASE_SECONDS = 30
_MAX_ACTIVE_RUNS = 20
_TERMINAL = {"completed", "failed"}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS delivery_runs (
    run_id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    question TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    attempt INTEGER NOT NULL DEFAULT 0,
    lease_until REAL,
    result_json TEXT,
    error TEXT,
    UNIQUE (actor, idempotency_key)
);
CREATE INDEX IF NOT EXISTS delivery_runs_by_actor ON delivery_runs (actor, created_at DESC);
CREATE TABLE IF NOT EXISTS delivery_run_events (
    run_id TEXT NOT NULL REFERENCES delivery_runs (run_id),
    sequence INTEGER NOT NULL,
    event TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (run_id, sequence)
);
"""


class RunConflict(Exception):
    """The same idempotency key was used for a different question."""


class RunQueueFull(Exception):
    """The local worker already has too many active runs."""


class RunSummary(BaseModel):
    run_id: str
    question: str
    created_at: str
    status: RunStatus


class RunSnapshot(RunSummary):
    result: Analysis | None = None
    error: RunError | None = None


@dataclass(frozen=True, slots=True)
class ClaimedRun:
    run_id: str
    actor: str
    question: str
    attempt: int


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    sequence: int
    event: str
    status: RunStatus


def _append_event(database: sqlite3.Connection, run_id: str, event: str, status: RunStatus) -> None:
    database.execute(
        """
        INSERT INTO delivery_run_events (run_id, sequence, event, status)
        SELECT ?, COALESCE(MAX(sequence), 0) + 1, ?, ?
        FROM delivery_run_events WHERE run_id = ?
        """,
        (run_id, event, status, run_id),
    )


class RunStore:
    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            mode = self.path.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise ValueError("OpsPilot run storage must be a private regular file") from None
        else:
            os.close(descriptor)
        with self.connect() as database:
            database.executescript(_SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=2)) as database:
            database.row_factory = sqlite3.Row
            database.execute("PRAGMA foreign_keys = ON")
            with database:
                yield database

    @staticmethod
    def _snapshot(row: sqlite3.Row) -> RunSnapshot:
        return RunSnapshot(
            run_id=row["run_id"],
            question=row["question"],
            created_at=row["created_at"],
            status=row["status"],
            result=json.loads(row["result_json"]) if row["result_json"] is not None else None,
            error=row["error"],
        )

    def create(self, actor: str, key: str, question: str) -> RunSnapshot:
        with self.connect() as database:
            database.execute("BEGIN IMMEDIATE")
            row = database.execute(
                "SELECT * FROM delivery_runs WHERE actor = ? AND idempotency_key = ?",
                (actor, key),
            ).fetchone()
            if row is not None:
                if row["question"] != question:
                    raise RunConflict
                return self._snapshot(row)

            active_count = database.execute(
                "SELECT COUNT(*) FROM delivery_runs WHERE status IN ('queued', 'running')"
            ).fetchone()[0]
            if active_count >= _MAX_ACTIVE_RUNS:
                raise RunQueueFull

            run_id = str(uuid4())
            created_at = datetime.now(timezone.utc).isoformat()
            database.execute(
                """INSERT INTO delivery_runs (run_id, actor, idempotency_key, question, created_at, status)
                VALUES (?, ?, ?, ?, ?, 'queued')""",
                (run_id, actor, key, question, created_at),
            )
            _append_event(database, run_id, "run.queued", "queued")
        return RunSnapshot(run_id=run_id, question=question, created_at=created_at, status="queued")

    def get(self, actor: str, run_id: str) -> RunSnapshot | None:
        with self.connect() as database:
            row = database.execute(
                "SELECT * FROM delivery_runs WHERE actor = ? AND run_id = ?", (actor, run_id),
            ).fetchone()
            return self._snapshot(row) if row is not None else None

    def recent(self, actor: str) -> list[RunSnapshot]:
        with self.connect() as database:
            rows = database.execute(
                """SELECT * FROM delivery_runs
                WHERE actor = ? ORDER BY created_at DESC, run_id DESC LIMIT 10""",
                (actor,),
            )
            return [self._snapshot(row) for row in rows]

    def claim(self, now: float) -> ClaimedRun | None:
        with self.connect() as database:
            database.execute("BEGIN IMMEDIATE")
            row = database.execute(
                """SELECT run_id, actor, question, attempt FROM delivery_runs
                WHERE status = 'queued' OR (status = 'running' AND lease_until <= ?)
                ORDER BY created_at, run_id LIMIT 1""",
                (now,),
            ).fetchone()
            if row is None:
                return None
            run_id, actor, question, attempt = row
            database.execute(
                """UPDATE delivery_runs SET status = 'running', attempt = ?, lease_until = ?
                WHERE run_id = ?""",
                (attempt + 1, now + _LEASE_SECONDS, run_id),
            )
            event = "run.restarted" if attempt else "run.started"
            _append_event(database, run_id, event, "running")
            return ClaimedRun(run_id, actor, question, attempt + 1)

    def record_progress(self, run: ClaimedRun, event: DeliveryStage) -> bool:
        with self.connect() as database:
            database.execute("BEGIN IMMEDIATE")
            active = database.execute(
                "SELECT 1 FROM delivery_runs WHERE run_id = ? AND status = 'running' AND attempt = ?",
                (run.run_id, run.attempt),
            ).fetchone()
            if active is None:
                return False
            _append_event(database, run.run_id, event, "running")
            return True

    def finish(
        self, run: ClaimedRun, *, result: Analysis | None = None, error: RunError | None = None
    ) -> bool:
        if (result is None) == (error is None):
            raise ValueError("Provide exactly one run result or error")
        status: RunStatus = "failed" if error is not None else "completed"
        result_json = json.dumps(asdict(result)) if result is not None else None
        with self.connect() as database:
            updated = database.execute(
                """UPDATE delivery_runs SET status = ?, result_json = ?, error = ?, lease_until = NULL
                WHERE run_id = ? AND status = 'running' AND attempt = ?""",
                (status, result_json, error, run.run_id, run.attempt),
            )
            if updated.rowcount == 0:
                return False
            _append_event(database, run.run_id, f"run.{status}", status)
            return True

    def events_after(
        self, actor: str, run_id: str, cursor: int
    ) -> tuple[list[ProgressEvent], bool] | None:
        with self.connect() as database:
            rows = database.execute(
                """
                SELECT r.status AS run_status, e.sequence, e.event, e.status
                FROM delivery_runs r
                LEFT JOIN delivery_run_events e ON e.run_id = r.run_id AND e.sequence > ?
                WHERE r.actor = ? AND r.run_id = ? ORDER BY e.sequence
                """,
                (cursor, actor, run_id),
            ).fetchall()
        if not rows:
            return None
        events = [
            ProgressEvent(row["sequence"], row["event"], row["status"])
            for row in rows if row["sequence"] is not None
        ]
        return events, rows[0]["run_status"] in _TERMINAL
