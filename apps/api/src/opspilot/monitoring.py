"""Opt-in Prometheus metrics for the private Ubuntu lab."""

from collections.abc import Callable, Sequence
from time import perf_counter

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, ProcessCollector, generate_latest
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .ollama import ModelUsage

_BUCKETS = (.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 30)


class LabMetrics:
    def __init__(self, postgres_check: Callable[[], bool] | None = None):
        self.registry = CollectorRegistry()
        ProcessCollector(registry=self.registry)
        self.postgres_check = postgres_check
        self.requests = Counter("opspilot_http_requests", "Finished HTTP requests.", ("route", "status_class"),
                                registry=self.registry)
        self.http_seconds = Histogram("opspilot_http_request_duration_seconds", "Full HTTP response duration.",
                                      ("route",), buckets=_BUCKETS, registry=self.registry)
        self.active = Gauge("opspilot_workflows_active", "Workflows currently executing.", ("workflow",),
                            registry=self.registry)
        self.outcomes = Counter("opspilot_workflow_outcomes", "Saved investigations or purchase review attempts.",
                                ("workflow", "outcome"), registry=self.registry)
        self.work_seconds = Histogram("opspilot_workflow_duration_seconds", "Worker execution duration.",
                                      ("workflow",), buckets=_BUCKETS, registry=self.registry)
        self.stage_seconds = Histogram("opspilot_stage_duration_seconds", "Observed workflow stage duration.",
                                       ("stage",), buckets=_BUCKETS, registry=self.registry)
        self.database_seconds = Histogram("opspilot_postgres_duration_seconds", "PostgreSQL reader call duration.",
                                          ("reader",), buckets=_BUCKETS, registry=self.registry)
        self.tokens = Counter("opspilot_model_tokens", "Tokens reported by successful local model calls.",
                              ("direction",), registry=self.registry)
        self.fallbacks = Counter("opspilot_model_fallbacks", "Local model fallbacks.", registry=self.registry)
        self.postgres_up = Gauge("opspilot_postgres_up", "Whether the scoped reader can connect and query.",
                                 registry=self.registry) if postgres_check else None
        for workflow in ("investigation", "purchase_review"):
            self.active.labels(workflow).set(0)
        for direction in ("input", "output"):
            self.tokens.labels(direction).inc(0)

    def observe(
        self, workflow: str, outcome: str, elapsed_ms: float,
        stages: Sequence[tuple[str, float]], usage: ModelUsage | None = None,
    ) -> None:
        self.outcomes.labels(workflow, outcome).inc()
        self.work_seconds.labels(workflow).observe(elapsed_ms / 1000)
        offsets = dict(stages)
        intervals = (
            ("inference", "delivery.model_checking",
             ("delivery.model_confirmed", "delivery.model_clarification", "delivery.model_fallback")),
            ("retrieval", "policy.lookup_started", ("policy.lookup_completed",)),
            ("simulation", "purchase.simulation_started", ("purchase.simulation_completed",)),
        )
        for name, start, ends in intervals:
            if start in offsets:
                end = next((offsets[event] for event in ends if event in offsets), None)
                if end is not None:
                    self.stage_seconds.labels(name).observe((end - offsets[start]) / 1000)
        if "delivery.model_fallback" in offsets:
            self.fallbacks.inc()
        if usage is not None:
            self.tokens.labels("input").inc(usage["input_tokens"])
            self.tokens.labels("output").inc(usage["output_tokens"])

    def time_database[T, **P](self, reader: str, execute: Callable[P, T]) -> Callable[P, T]:
        latency = self.database_seconds.labels(reader)

        def timed(*args: P.args, **kwargs: P.kwargs) -> T:
            with latency.time():
                return execute(*args, **kwargs)

        return timed

    def scrape(self) -> Response:
        if self.postgres_check is not None and self.postgres_up is not None:
            self.postgres_up.set(int(self.postgres_check()))
        return Response(generate_latest(self.registry), headers={"content-type": CONTENT_TYPE_LATEST})


class RequestMetricsMiddleware:
    def __init__(self, app: ASGIApp, metrics: LabMetrics):
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        status = "5xx"

        async def observe_response(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = f'{message["status"] // 100}xx'
            await send(message)

        try:
            await self.app(scope, receive, observe_response)
        finally:
            # The router pattern is fixed in code. Never use the requested URL as a label.
            route = getattr(scope.get("route"), "path", "unmatched")
            self.metrics.requests.labels(route, status).inc()
            self.metrics.http_seconds.labels(route).observe(perf_counter() - started)
