"""Execute durable investigations and approved simulations independently of HTTP connections."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter, time
from typing import TYPE_CHECKING

from .delivery import DeliveryStage, ScopeDenied
from .delivery_graph import IntentClassifier, resume_purchase_graph, run_delivery_graph
from .delivery_store import DeliveryReader, DeliveryStoreUnavailable
from .metrics import DeliveryOutcome, ReviewAttemptOutcome, record_delivery_metrics, record_purchase_metrics
from .ollama import ModelUsage
from .policies import PolicyEmbeddings, PolicyRanker
from .purchase_tool import PurchaseToolUnavailable
from .purchases import PurchaseStage, PurchaseStore
from .run_store import ClaimedRun, RunStore

if TYPE_CHECKING:
    from .monitoring import LabMetrics

log = logging.getLogger(__name__)
IDLE_SECONDS = 0.15


def run_next(
    store: RunStore, reader: DeliveryReader | None, classifier: IntentClassifier | None,
    embeddings: PolicyEmbeddings | None,
    policy_ranker: PolicyRanker | None = None,
    metrics_path: Path | None = None,
    telemetry: LabMetrics | None = None,
) -> bool:
    run = store.claim(time())
    if run is None:
        return False

    with telemetry.active.labels("investigation").track_inprogress() if telemetry else nullcontext():
        _finish_investigation(store, run, reader, classifier, embeddings, policy_ranker, metrics_path, telemetry)
    return True


def _finish_investigation(
    store: RunStore, run: ClaimedRun, reader: DeliveryReader | None, classifier: IntentClassifier | None,
    embeddings: PolicyEmbeddings | None, policy_ranker: PolicyRanker | None,
    metrics_path: Path | None, telemetry: LabMetrics | None,
) -> None:
    measured = metrics_path is not None or telemetry is not None
    started = perf_counter()
    stages: list[tuple[DeliveryStage, float]] = []
    usage: ModelUsage | None = None
    outcome: DeliveryOutcome

    def publish(event: DeliveryStage) -> None:
        if store.record_progress(run, event) and measured:
            stages.append((event, (perf_counter() - started) * 1000))

    def observe_model(sample: ModelUsage) -> None:
        nonlocal usage
        usage = sample

    try:
        result = run_delivery_graph(
            run.question, run.actor, reader=reader, publish=publish, classifier=classifier,
            observe_model=observe_model if measured else None,
            embeddings=embeddings, policy_ranker=policy_ranker,
        )
    except ScopeDenied:
        outcome = "scope_denied"
        saved = store.finish(run, error=outcome)
    except DeliveryStoreUnavailable:
        outcome = "database_unavailable"
        saved = store.finish(run, error=outcome)
    except Exception as exc:
        log.error("Delivery run %s failed (%s)", run.run_id, type(exc).__name__)
        outcome = "analysis_failed"
        saved = store.finish(run, error=outcome)
    else:
        outcome = result.status
        saved = store.finish(run, result=result)
    if saved and measured:
        elapsed_ms = (perf_counter() - started) * 1000
        if metrics_path is not None:
            record_delivery_metrics(metrics_path, run.run_id, outcome, elapsed_ms, stages, usage)
        if telemetry is not None:
            telemetry.observe("investigation", outcome, elapsed_ms, stages, usage)


async def work_delivery_runs(
    store: RunStore, reader: DeliveryReader | None, stop: asyncio.Event, *,
    classifier: IntentClassifier | None = None,
    embeddings: PolicyEmbeddings | None = None,
    policy_ranker: PolicyRanker | None = None,
    metrics_path: Path | None = None,
    telemetry: LabMetrics | None = None,
) -> None:
    while not stop.is_set():
        try:
            if await asyncio.to_thread(run_next, store, reader, classifier, embeddings, policy_ranker, metrics_path, telemetry):
                continue
        except sqlite3.Error as exc:
            log.warning("Run storage operation failed (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=IDLE_SECONDS)
        except TimeoutError:
            pass


def _resume_review(
    store: PurchaseStore, proposal_id: str, metrics_path: Path | None, telemetry: LabMetrics | None = None,
) -> None:
    if metrics_path is None and telemetry is None:
        resume_purchase_graph(store, proposal_id)
        return

    started = perf_counter()
    stages: list[tuple[PurchaseStage, float]] = []

    def publish(event: PurchaseStage) -> None:
        stages.append((event, (perf_counter() - started) * 1000))

    def record(outcome: ReviewAttemptOutcome) -> None:
        elapsed_ms = (perf_counter() - started) * 1000
        if metrics_path is not None:
            record_purchase_metrics(metrics_path, proposal_id, outcome, elapsed_ms, stages)
        if telemetry is not None:
            telemetry.observe("purchase_review", outcome, elapsed_ms, stages)

    try:
        result = resume_purchase_graph(store, proposal_id, publish=publish)
    except PurchaseToolUnavailable:
        record("tool_unavailable")
        raise
    except sqlite3.Error:
        record("storage_unavailable")
        raise
    else:
        record(result.status if result is not None else "no_tool_dispatched")


async def work_purchase_reviews(
    store: PurchaseStore, stop: asyncio.Event, *, metrics_path: Path | None = None,
    telemetry: LabMetrics | None = None,
) -> None:
    while not stop.is_set():
        retry_delay = IDLE_SECONDS
        try:
            proposal_id = await asyncio.to_thread(store.ready_review)
            if proposal_id is not None:
                with telemetry.active.labels("purchase_review").track_inprogress() if telemetry else nullcontext():
                    await asyncio.to_thread(_resume_review, store, proposal_id, metrics_path, telemetry)
                continue
        except sqlite3.Error as exc:
            log.warning("Simulated purchase storage operation failed (%s)", type(exc).__name__)
        except PurchaseToolUnavailable:
            log.warning("Local purchase simulator did not acknowledge the review. Retrying the durable decision.")
            retry_delay = 2
        try:
            await asyncio.wait_for(stop.wait(), timeout=retry_delay)
        except TimeoutError:
            pass
