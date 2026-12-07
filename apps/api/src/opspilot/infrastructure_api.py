"""Administrator-only API and private history for local infrastructure diagnostics."""

import hmac
import os
import re
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, StringConstraints

from .delivery_graph import run_infrastructure_graph
from .infrastructure import Diagnosis, Diagnostics, Prometheus
from .run_store import RunStore

_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43,128}", re.ASCII)
_MAX_SAVED = 100
_SCHEMA = """
CREATE TABLE IF NOT EXISTS infrastructure_investigations (
    investigation_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    diagnosis TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS infrastructure_recent
    ON infrastructure_investigations (started_at DESC, investigation_id DESC);
CREATE INDEX IF NOT EXISTS delivery_failed_recent
    ON delivery_runs (created_at DESC) WHERE status = 'failed';
"""


class DiagnosticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=350)]


class SavedDiagnosis(BaseModel):
    investigation_id: UUID
    started_at: datetime
    diagnosis: Diagnosis


def load_admin_token(path: Path) -> str:
    # Open once and validate the descriptor before reading. Reject symlinks, pipes and shared files.
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
            info = os.fstat(file.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                    or info.st_uid != os.geteuid()):
                raise ValueError
            contents = file.read(130).removesuffix(b"\n").decode("ascii")
        if _TOKEN_PATTERN.fullmatch(contents):
            return contents
    except (OSError, ValueError):
        pass
    raise ValueError("AIOps requires an API-user-owned private file containing a valid administrator token.")


def initialize_history(store: RunStore) -> None:
    with store.connect() as db:
        db.executescript(_SCHEMA)


def _diagnosis(row: sqlite3.Row) -> SavedDiagnosis:
    return SavedDiagnosis(investigation_id=row["investigation_id"], started_at=row["started_at"],
                          diagnosis=Diagnosis.model_validate_json(row["diagnosis"]))


def infrastructure_router(store: RunStore, token: str, prometheus_port: int) -> APIRouter:
    bearer = HTTPBearer(auto_error=False)

    def require_admin(
        response: Response,
        credential: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> None:
        if (credential is None or not _TOKEN_PATTERN.fullmatch(credential.credentials)
                or not hmac.compare_digest(credential.credentials, token)):
            raise HTTPException(401, "A local infrastructure administrator token is required.",
                                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(prefix="/api/v1/infrastructure/investigations", tags=["Infrastructure diagnostics"],
                       dependencies=[Depends(require_admin)])
    diagnostics = Diagnostics(Prometheus(prometheus_port), store)
    slots = BoundedSemaphore(2)

    @router.post("", status_code=201)
    def investigate(request: DiagnosticRequest) -> SavedDiagnosis:
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "Both diagnostic slots are busy. Try again shortly.",
                                headers={"Retry-After": "2", "Cache-Control": "no-store"})
        try:
            started_at = datetime.now(timezone.utc)
            investigation_id = uuid4()
            diagnosis = run_infrastructure_graph(request.question, started_at, diagnostics)
            saved = SavedDiagnosis(investigation_id=investigation_id, started_at=started_at, diagnosis=diagnosis)
            with store.connect() as db:
                db.execute(
                    "INSERT INTO infrastructure_investigations VALUES (?, ?, ?)",
                    (str(investigation_id), started_at.isoformat(), diagnosis.model_dump_json()),
                )
                db.execute(
                    """DELETE FROM infrastructure_investigations WHERE investigation_id IN (
                        SELECT investigation_id FROM infrastructure_investigations
                        ORDER BY started_at DESC, investigation_id DESC LIMIT -1 OFFSET ?
                    )""", (_MAX_SAVED,),
                )
        except sqlite3.Error:
            raise HTTPException(503, "The infrastructure investigation journal is unavailable.") from None
        finally:
            slots.release()
        return saved

    @router.get("")
    def history() -> list[SavedDiagnosis]:
        try:
            with store.connect() as db:
                rows = db.execute(
                    """SELECT * FROM infrastructure_investigations
                    ORDER BY started_at DESC, investigation_id DESC LIMIT 10"""
                ).fetchall()
        except sqlite3.Error:
            raise HTTPException(503, "The infrastructure investigation journal is unavailable.") from None
        return [_diagnosis(row) for row in rows]

    @router.get("/{investigation_id}")
    def reopen(investigation_id: UUID) -> SavedDiagnosis:
        try:
            with store.connect() as db:
                row = db.execute(
                    "SELECT * FROM infrastructure_investigations WHERE investigation_id = ?",
                    (str(investigation_id),),
                ).fetchone()
        except sqlite3.Error:
            raise HTTPException(503, "The infrastructure investigation journal is unavailable.") from None
        if row is None:
            raise HTTPException(404, "Infrastructure investigation not found.")
        return _diagnosis(row)

    return router
