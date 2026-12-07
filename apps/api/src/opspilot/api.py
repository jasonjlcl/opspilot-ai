"""HTTP entry points for the local synthetic-data demo."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date
from functools import partial
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .delivery import Analysis, ScopeDenied, analyze_delivery, delivery_principal, delivery_scope
from .delivery_graph import IntentClassifier
from .delivery_store import DeliveryReader, DeliveryStoreUnavailable, Principal
from .fixtures import ORGANIZATION
from .infrastructure_api import infrastructure_router, initialize_history, load_admin_token
from .ollama import classify_delivery
from .policies import PolicyEmbeddings, PolicyRanker, lookup_policy, resolve_citation
from .policy_evidence import PolicyCitation, PolicyFinding
from .purchase_api import purchase_router
from .purchases import PurchaseStore
from .reports import delivery_csv, delivery_report
from .run_store import ProgressEvent, RunConflict, RunQueueFull, RunSnapshot, RunStore, RunSummary
from .run_worker import IDLE_SECONDS, work_delivery_runs, work_purchase_reviews

ActorHeader = Annotated[str, Header(alias="X-OpsPilot-Actor")]
type AuthorizedStream = tuple[str, str, int, tuple[list[ProgressEvent], bool]]


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class PolicyRequest(DeliveryRequest):
    as_of: date | None = None


def _require_local_peer(request: Request) -> None:
    try:
        local = request.client is not None and ip_address(request.client.host).is_loopback
    except ValueError:
        local = False
    if not local:
        raise HTTPException(403, "The demo API accepts loopback clients only.")
    origin = request.headers.get("origin")
    if origin is not None:
        try:
            url = urlsplit(origin)
            valid = (
                url.scheme in {"http", "https"} and url.hostname in {"localhost", "127.0.0.1", "::1"}
                and url.username is None and url.password is None and not (url.path or url.query or url.fragment)
            )
        except ValueError:
            valid = False
        if not valid:
            raise HTTPException(403, "Only local browser origins can use the demo API.")


def _visible_snapshot(run: RunSnapshot, principal: Principal) -> RunSnapshot:
    result = run.result
    if result is None or result.policy is None or result.policy.citation is None:
        return run
    citation = result.policy.citation
    current = resolve_citation(principal, citation.doc_key, citation.revision, citation.section)
    if current == citation:
        return run
    finding = PolicyFinding("insufficient_evidence", result.policy.as_of)
    if result.evidence or result.capacity:
        return run.model_copy(update={"result": replace(result, policy=finding)})
    return run.model_copy(update={"result": Analysis(
        "insufficient_evidence", "No applicable policy clause was found.", [], policy=finding,
    )})


def create_app(*, run_db_path: Path | None = None) -> FastAPI:
    backend = os.environ.get("OPSPILOT_DB_BACKEND", "fixture")
    reader: DeliveryReader | None = None
    if backend == "postgres":
        from .postgres_store import PostgresDeliveryReader, PostgresSettings

        reader = PostgresDeliveryReader(PostgresSettings.from_env())
    elif backend != "fixture":
        raise ValueError("OPSPILOT_DB_BACKEND must be fixture or postgres")

    intent_mode = os.environ.get("OPSPILOT_INTENT_MODE", "fixture")
    cpu_only = os.environ.get("OPSPILOT_OLLAMA_CPU", "0") == "1"
    if intent_mode not in {"fixture", "ollama"}:
        raise ValueError("OPSPILOT_INTENT_MODE must be fixture or ollama")

    classifier: IntentClassifier | None = (
        partial(classify_delivery, cpu_only=cpu_only) if intent_mode == "ollama" else None
    )
    policy_mode = os.environ.get("OPSPILOT_POLICY_MODE", "fixture")
    embeddings: PolicyEmbeddings | None = None
    policy_ranker: PolicyRanker | None = None
    if policy_mode in {"semantic", "pgvector"}:
        from .policy_embeddings import PolicyEmbedder

        model_path = os.environ.get("OPSPILOT_BGE_DIR", ".opspilot-runtime/bge-small-en-v1.5")
        embeddings = PolicyEmbedder(Path(model_path))
    elif policy_mode != "fixture":
        raise ValueError("OPSPILOT_POLICY_MODE must be fixture, semantic or pgvector")
    if policy_mode == "pgvector":
        from .postgres_policies import PostgresPolicyRanker
        from .postgres_store import PostgresSettings

        policy_ranker = PostgresPolicyRanker(PostgresSettings.from_env())
    telemetry = None
    if os.environ.get("OPSPILOT_PROMETHEUS") == "1":
        from .monitoring import LabMetrics, RequestMetricsMiddleware

        postgres_check = None
        if reader is not None or policy_ranker is not None:
            from psycopg import Error

            from .postgres_store import READER_ROLES, PostgresSettings

            settings = PostgresSettings.from_env()

            def postgres_check() -> bool:
                try:
                    with settings.connect(READER_ROLES["east-analyst"]) as connection:
                        connection.read_only = True
                        connection.execute("SET LOCAL statement_timeout = '1s'")
                        return connection.execute("SELECT 1").fetchone() == (1,)
                except (Error, OSError, ValueError):
                    return False

        telemetry = LabMetrics(postgres_check)
        if reader is not None:
            reader = telemetry.time_database("delivery", reader)
        if policy_ranker is not None:
            policy_ranker = telemetry.time_database("policy", policy_ranker)
    store = RunStore(run_db_path or Path(os.environ.get("OPSPILOT_RUN_DB", ".opspilot-state/runs.sqlite3")))
    purchases = PurchaseStore(store)
    admin_token_path = os.environ.get("OPSPILOT_AIOPS_TOKEN_FILE")
    admin_token = load_admin_token(Path(admin_token_path)) if admin_token_path is not None else None
    metrics_file = os.environ.get("OPSPILOT_METRICS_FILE")
    metrics_path = Path(metrics_file) if metrics_file else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await asyncio.to_thread(store.initialize)
        await asyncio.to_thread(purchases.initialize)
        if admin_token is not None:
            await asyncio.to_thread(initialize_history, store)
        stop = asyncio.Event()
        worker = asyncio.create_task(work_delivery_runs(
            store, reader, stop, classifier=classifier, embeddings=embeddings, policy_ranker=policy_ranker,
            metrics_path=metrics_path, telemetry=telemetry,
        ))
        purchase_worker = asyncio.create_task(work_purchase_reviews(
            purchases, stop, metrics_path=metrics_path, telemetry=telemetry,
        ))
        try:
            yield
        finally:
            stop.set()
            await asyncio.gather(worker, purchase_worker)

    app = FastAPI(
        title="OpsPilot AI", version="0.1.0", lifespan=lifespan, dependencies=[Depends(_require_local_peer)],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.include_router(purchase_router(purchases))
    if admin_token is not None:
        prometheus_port = int(os.environ.get("OPSPILOT_AIOPS_PROMETHEUS_PORT", "9090"))
        if not 1 <= prometheus_port <= 65535:
            raise ValueError("AIOps Prometheus port must be between 1 and 65535.")
        app.include_router(infrastructure_router(store, admin_token, prometheus_port))
    if telemetry is not None:
        app.add_middleware(RequestMetricsMiddleware, metrics=telemetry)
        app.add_api_route("/metrics", telemetry.scrape, methods=["GET"], include_in_schema=False)

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "mode": "postgres-fixtures" if backend == "postgres" else "synthetic-fixtures",
        }

    @app.post("/api/v1/analysis/delivery")
    def delivery(
        request: DeliveryRequest,
        actor: ActorHeader = "analyst",
    ) -> Analysis:
        try:
            return analyze_delivery(request.question, actor, reader=reader)
        except ScopeDenied:
            raise HTTPException(
                status_code=403,
                detail="This demo identity does not have access to the requested delivery data.",
            ) from None
        except DeliveryStoreUnavailable:
            raise HTTPException(
                status_code=503,
                detail="The local PostgreSQL delivery reader is unavailable.",
            ) from None

    @app.post("/api/v1/policies/search")
    def policy_search(request: PolicyRequest, actor: ActorHeader = "analyst") -> PolicyFinding:
        try:
            principal = delivery_principal(actor)
            delivery_scope(request.question, principal)
        except ScopeDenied:
            raise HTTPException(403, "This demo identity cannot search the requested scope.") from None
        try:
            return lookup_policy(
                request.question, principal, as_of=request.as_of, embeddings=embeddings, ranker=policy_ranker,
            )
        except DeliveryStoreUnavailable:
            raise HTTPException(503, "The local policy vector index is unavailable or out of date.") from None

    @app.get("/api/v1/policies/{doc_key}/{revision}/{section}")
    def policy_citation(
        doc_key: str, revision: int, section: str, actor: ActorHeader = "analyst",
    ) -> PolicyCitation:
        try:
            citation = resolve_citation(delivery_principal(actor), doc_key, revision, section)
        except ScopeDenied:
            citation = None
        if citation is None:
            raise HTTPException(404, "Policy citation not found.")
        return citation

    @app.post("/api/v1/runs", status_code=202)
    def create_run(
        request: DeliveryRequest,
        key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9_-]{1,100}$")],
        actor: ActorHeader = "analyst",
    ) -> RunSnapshot:
        try:
            principal = delivery_principal(actor)
            if principal.organization != ORGANIZATION:
                raise ScopeDenied
            run = store.create(actor, key, request.question)
            return _visible_snapshot(_check_run_scope(run, principal), principal)
        except ScopeDenied:
            raise HTTPException(403, "Unknown delivery demo identity.") from None
        except RunConflict:
            raise HTTPException(409, "This idempotency key belongs to a different question.") from None
        except RunQueueFull:
            raise HTTPException(429, "The local investigation queue is full.", headers={"Retry-After": "2"}) from None

    @app.get("/api/v1/runs")
    def list_runs(actor: ActorHeader = "analyst") -> list[RunSummary]:
        try:
            principal = delivery_principal(actor)
        except ScopeDenied:
            return []
        if principal.organization != ORGANIZATION:
            return []
        return [run for run in store.recent(actor) if _run_in_scope(run, principal)]

    def _run_in_scope(run: RunSnapshot, principal: Principal) -> bool:
        evidence = (run.result.evidence or run.result.capacity) if run.result else None
        return principal.organization == ORGANIZATION and (evidence is None or set(evidence.scope).issubset(principal.hubs))

    def _check_run_scope(run: RunSnapshot, principal: Principal) -> RunSnapshot:
        if not _run_in_scope(run, principal):
            raise HTTPException(404, "Delivery run not found.")
        return run

    def _owned_run(run_id: str, actor: str) -> tuple[RunSnapshot, Principal]:
        try:
            principal = delivery_principal(actor)
        except ScopeDenied:
            raise HTTPException(404, "Delivery run not found.") from None
        run = store.get(actor, run_id)
        if run is None:
            raise HTTPException(404, "Delivery run not found.")
        return _check_run_scope(run, principal), principal

    @app.get("/api/v1/runs/{run_id}")
    def read_run(run_id: UUID, actor: ActorHeader = "analyst") -> RunSnapshot:
        run, principal = _owned_run(str(run_id), actor)
        return _visible_snapshot(run, principal)

    @app.get("/api/v1/runs/{run_id}/report", response_class=Response)
    def export_run(run_id: UUID, format: Literal["csv", "html"] = "csv", actor: ActorHeader = "analyst") -> Response:
        run = read_run(run_id, actor)
        result = run.result
        if result is None or result.status != "complete" or result.evidence is None:
            raise HTTPException(409, "This investigation has no completed delivery comparison to export.")
        if format == "csv":
            body = delivery_csv(run.run_id, result, result.evidence)
            media_type = "text/csv"
        else:
            body = delivery_report(run.run_id, result, result.evidence)
            media_type = "text/html"
        return Response(body, media_type=media_type, headers={
            "Content-Disposition": f'attachment; filename="opspilot-{run_id}.{format}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        })

    def _event_batch(actor: str, run_id: str, cursor: int) -> tuple[list[ProgressEvent], bool] | None:
        # Each replay poll checks the current fixture role and the saved run scope.
        try:
            _owned_run(run_id, actor)
        except HTTPException:
            return None
        return store.events_after(actor, run_id, cursor)

    def authorize_run_stream(
        run_id: UUID,
        actor: ActorHeader = "analyst",
        last_event_id: Annotated[int, Header(alias="Last-Event-ID", ge=0, le=2**63 - 1)] = 0,
    ) -> AuthorizedStream:
        run_key = str(run_id)
        first_batch = _event_batch(actor, run_key, last_event_id)
        if first_batch is None:
            raise HTTPException(404, "Delivery run not found.")
        return actor, run_key, last_event_id, first_batch

    @app.get("/api/v1/runs/{run_id}/events", response_class=EventSourceResponse)
    async def run_events(
        authorization: Annotated[AuthorizedStream, Depends(authorize_run_stream)],
    ) -> AsyncIterator[ServerSentEvent]:
        actor, run_key, cursor, batch = authorization
        while batch is not None:
            events, terminal = batch
            for progress in events:
                cursor = progress.sequence
                yield ServerSentEvent(
                    event=progress.event, id=str(cursor), data={"status": progress.status},
                )
            if terminal:
                return
            await asyncio.sleep(IDLE_SECONDS)
            batch = await asyncio.to_thread(_event_batch, actor, run_key, cursor)

    return app


app = create_app()
