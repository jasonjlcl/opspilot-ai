"""Opt-in worker timing records with a fixed, payload-free schema."""

import json
import logging
import os
import stat
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from .delivery import DeliveryStage
from .ollama import ModelUsage
from .purchases import PurchaseStage
from .run_store import RunError

type DeliveryOutcome = RunError | Literal["complete", "clarification", "insufficient_evidence"]
type ReviewAttemptOutcome = Literal[
    "applied", "blocked", "expired", "no_tool_dispatched", "tool_unavailable", "storage_unavailable",
]

log = logging.getLogger(__name__)


def record_delivery_metrics(
    path: Path, run_id: str, outcome: DeliveryOutcome, elapsed_ms: float,
    stages: list[tuple[DeliveryStage, float]], usage: ModelUsage | None,
) -> None:
    _append(path, "delivery_investigation", "run_id", run_id, outcome, elapsed_ms, stages, usage)


def record_purchase_metrics(
    path: Path, proposal_id: str, outcome: ReviewAttemptOutcome, elapsed_ms: float,
    stages: list[tuple[PurchaseStage, float]],
) -> None:
    _append(path, "purchase_review", "proposal_id", proposal_id, outcome, elapsed_ms, stages)


def _append(
    path: Path, workflow: str, id_field: str, record_id: str, outcome: str, elapsed_ms: float,
    stages: Sequence[tuple[str, float]], usage: ModelUsage | None = None,
) -> None:
    row = {
        "version": 1,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "workflow": workflow,
        id_field: record_id,
        "outcome": outcome,
        "elapsed_ms": round(elapsed_ms, 2),
        "stages": [{"event": event, "offset_ms": round(offset, 2)} for event, offset in stages],
    }
    if usage is not None:
        row["model_usage"] = usage
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(descriptor, "wb", buffering=0) as output:
            file = os.fstat(output.fileno())
            if not stat.S_ISREG(file.st_mode) or file.st_uid != os.getuid() or file.st_mode & 0o077:
                raise OSError("Metrics destination must be a private local file")
            row_bytes = (json.dumps(row, separators=(",", ":")) + "\n").encode()
            if output.write(row_bytes) != len(row_bytes):
                raise OSError("Metrics record was not fully written")
    except OSError:
        log.warning("Local workflow metrics unavailable")
