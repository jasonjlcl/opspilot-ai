"""Fixed diagnostic queries and deterministic explanations for the private lab."""

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from http.client import HTTPConnection, HTTPException
from typing import Literal
from urllib.parse import urlencode

from pydantic import BaseModel

from .run_store import RunStore

type Topic = Literal["health", "latency", "cpu", "memory", "database", "failure", "errors", "inference", "disk", "restart"]
_PATTERNS: tuple[tuple[Topic, str], ...] = (
    ("restart", r"\b(?:restart(?:ed|s)?|reboot(?:ed)?)\b"),
    ("failure", r"\b(?:investigations?|workflows?)\b.*\b(?:fail(?:ed|ures?)?|errors?)\b"),
    ("inference", r"\b(?:ollama|llm|inference|model)\b"),
    ("database", r"\b(?:postgres(?:ql)?|database|pgvector)\b"),
    ("disk", r"\b(?:disk|filesystem|storage)\b"),
    ("memory", r"\b(?:memory|ram|swap)\b"),
    ("cpu", r"\b(?:cpu|processor)\b"),
    ("errors", r"\b(?:errors?|5xx)\b"),
    ("latency", r"\b(?:latency|slow(?:er|down)?|response time)\b"),
    ("health", r"\b(?:healthy|health|status)\b"),
)


class Evidence(BaseModel):
    name: str
    source: Literal["prometheus", "workflow_journal"]
    reference: str
    timestamp: datetime
    timestamp_kind: Literal["query_evaluation", "workflow_created"]
    value: float | str
    unit: str


class Diagnosis(BaseModel):
    topic: Topic | None
    status: Literal["observed", "partial", "insufficient_evidence", "clarification"]
    summary: str
    evidence: list[Evidence]
    missing: list[str]
    correlations: list[str]
    confirmed_causes: list[str]


@dataclass(frozen=True)
class Metric:
    expression: str
    unit: str
    job: str


_DELIVERY = '{job="opspilot",route="/api/v1/analysis/delivery"}'
_INFERENCE = '{job="opspilot",stage="inference"}'


def _p95(histogram: str, labels: str, minimum: int) -> str:
    return (
        f"histogram_quantile(0.95, sum by (le) (rate({histogram}_bucket{labels}[5m])))"
        f" and on() (sum(increase({histogram}_count{labels}[5m])) >= {minimum})"
    )


_METRICS = {
    "api_scrape": Metric('max(up{job="opspilot"})', "boolean", "opspilot"),
    "node_scrape": Metric('max(up{job="node"})', "boolean", "node"),
    "host_cpu": Metric('100 * (1 - avg(rate(node_cpu_seconds_total{job="node",mode="idle"}[5m])))', "%", "node"),
    "api_cpu": Metric('sum(rate(process_cpu_seconds_total{job="opspilot"}[5m]))', "CPU cores", "opspilot"),
    "exporter_cpu": Metric('sum(rate(process_cpu_seconds_total{job="node"}[5m]))', "CPU cores", "node"),
    "memory_available": Metric(
        '100 * sum(node_memory_MemAvailable_bytes{job="node"}) / sum(node_memory_MemTotal_bytes{job="node"})',
        "%", "node",
    ),
    "disk_used": Metric(
        '100 * (1 - min(node_filesystem_avail_bytes{job="node",mountpoint="/"}'
        ' / node_filesystem_size_bytes{job="node",mountpoint="/"}))',
        "%", "node",
    ),
    "postgres_reader": Metric('min(opspilot_postgres_up{job="opspilot"})', "boolean", "opspilot"),
    "delivery_p95": Metric(_p95("opspilot_http_request_duration_seconds", _DELIVERY, 10), "seconds", "opspilot"),
    "server_errors": Metric(
        'sum(increase(opspilot_http_requests_total{job="opspilot",status_class="5xx"}[5m]))',
        "estimated count", "opspilot",
    ),
    "inference_p95": Metric(_p95("opspilot_stage_duration_seconds", _INFERENCE, 10), "seconds", "opspilot"),
    "model_fallbacks": Metric('sum(increase(opspilot_model_fallbacks_total{job="opspilot"}[5m]))',
                              "estimated count", "opspilot"),
    "api_started": Metric('max(process_start_time_seconds{job="opspilot"})', "Unix seconds", "opspilot"),
    "api_start_changes": Metric('sum(changes(process_start_time_seconds{job="opspilot"}[30m]))',
                                "count", "opspilot"),
}

_TOPICS: dict[Topic, tuple[str, ...]] = {
    "health": ("api_scrape", "node_scrape", "postgres_reader", "host_cpu", "memory_available", "disk_used"),
    "latency": ("delivery_p95", "server_errors"),
    "cpu": ("host_cpu", "api_cpu", "exporter_cpu"),
    "memory": ("memory_available", "delivery_p95"),
    "database": ("postgres_reader", "api_scrape"),
    "failure": (),
    "errors": ("server_errors",),
    "inference": ("inference_p95", "model_fallbacks"),
    "disk": ("disk_used",),
    "restart": ("api_started", "api_start_changes"),
}
_COMPARISON = {"latency": "delivery_p95", "inference": "inference_p95"}
_FAILURE_MESSAGES = {
    "database_unavailable": "The worker recorded an unavailable data dependency.",
    "scope_denied": "The worker recorded an access-scope denial.",
    "analysis_failed": "The worker recorded an internal analysis failure. The underlying cause is unknown.",
}
_WINDOW = timedelta(minutes=5)
_DISK_THRESHOLD = 85


def classify(question: str) -> Topic | None:
    return next((topic for topic, pattern in _PATTERNS if re.search(pattern, question, re.I)), None)


class Prometheus:
    """Read one scalar per approved expression from the guest's private collector."""

    def __init__(self, port: int = 9090):
        self.port = port

    def read(self, name: str, at: datetime) -> Evidence | None:
        metric = _METRICS[name]
        target = f'up{{job="{metric.job}"}}'
        fresh = f"max(timestamp({target})) > time() - 90"
        if name not in {"api_scrape", "node_scrape"}:
            fresh = f"({fresh}) and on() (min({target}) == 1)"
        expression = f"({metric.expression}) and on() ({fresh})"
        params = urlencode({"query": expression, "time": at.timestamp(), "timeout": "1s"})
        connection = HTTPConnection("127.0.0.1", self.port, timeout=1.5)
        try:
            connection.request("GET", f"/api/v1/query?{params}")
            with connection.getresponse() as response:
                if response.status != 200:
                    return None
                payload = response.read(32_769)
            if len(payload) > 32_768:
                return None
            packet = json.loads(payload)
            result = packet["data"]["result"]
            if (packet["status"] != "success" or packet.get("warnings")
                    or packet["data"]["resultType"] != "vector" or len(result) != 1):
                return None
            observed, value = map(float, result[0]["value"])
            if (not math.isfinite(observed) or not math.isfinite(value) or value < 0
                    or abs(observed - at.timestamp()) > 1
                    or (metric.unit == "boolean" and value not in {0, 1})
                    or (metric.unit == "%" and value > 100)):
                return None
        except (OSError, HTTPException, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
            return None
        finally:
            connection.close()
        return Evidence(name=name, source="prometheus", reference=metric.expression, timestamp=at,
                        timestamp_kind="query_evaluation", value=value, unit=metric.unit)


def failure_events(store: RunStore, at: datetime) -> list[Evidence]:
    since = at - timedelta(minutes=30)
    with store.connect() as db:
        rows = db.execute(
            """
            SELECT created_at, error FROM delivery_runs
            WHERE status = 'failed' AND created_at BETWEEN ? AND ? AND error IN (?, ?, ?)
            ORDER BY created_at DESC LIMIT 5
            """,
            (since.isoformat(), at.isoformat(), *_FAILURE_MESSAGES),
        ).fetchall()
    return [
        Evidence(name="workflow_failure", source="workflow_journal", reference="delivery_runs.error",
                 timestamp=datetime.fromisoformat(row["created_at"]), timestamp_kind="workflow_created",
                 value=row["error"], unit="error code")
        for row in rows
    ]


@dataclass
class Diagnostics:
    metrics: Prometheus
    journal: RunStore

    def collect(self, topic: Topic, at: datetime) -> tuple[list[Evidence], list[str]]:
        evidence: list[Evidence] = []
        missing: list[str] = []

        def read(name: str, when: datetime = at, label: str | None = None) -> Evidence | None:
            result = self.metrics.read(name, when)
            label = label or name
            if result is None:
                missing.append(label)
            else:
                evidence.append(result.model_copy(update={"name": label}))
            return result

        facts = {name: read(name) for name in _TOPICS[topic]}
        if topic in _COMPARISON:
            metric = _COMPARISON[topic]
            read(metric, at - _WINDOW, f"{metric}_previous")
        if topic == "restart" and (start := facts["api_started"]) is not None:
            epoch = float(start.value)
            if at.timestamp() - 1800 <= epoch < at.timestamp():
                previous = at - timedelta(seconds=at.timestamp() - epoch + 1)
                read("api_scrape", previous, "api_scrape_before_start")
                read("server_errors", previous, "server_errors_before_start")
            else:
                missing.append("evidence_before_recent_start")
        if topic in {"failure", "errors"}:
            failures = failure_events(self.journal, at)
            evidence.extend(failures)
            if topic == "failure" and not failures:
                missing.append("recent_workflow_failure")
        return evidence, missing


def explain(topic: Topic | None, evidence: list[Evidence], missing: list[str]) -> Diagnosis:
    facts = {item.name: item.value for item in evidence if isinstance(item.value, float)}
    failures = [str(item.value) for item in evidence if item.name == "workflow_failure"]
    correlations: list[str] = []
    causes: list[str] = []

    if topic is None:
        summary = "Ask about host health, API latency, CPU, memory, disk, PostgreSQL, errors, inference, or a restart."
    elif not evidence:
        summary = "The approved sources returned no usable evidence for this question."
    elif topic == "health":
        unhealthy = [key for key in ("api_scrape", "node_scrape", "postgres_reader") if facts.get(key) == 0]
        flagged = unhealthy + (["root disk above 85%"] if facts.get("disk_used", 0) > _DISK_THRESHOLD else [])
        summary = f"Checks flagged {', '.join(flagged)}." if flagged else "Available checks show no scrape or disk alert condition."
        if "host_cpu" in facts or "memory_available" in facts:
            summary += " CPU and memory readings describe the sampled host."
    elif topic in _COMPARISON:
        name = _COMPARISON[topic]
        if name in facts and f"{name}_previous" in facts:
            current, previous = facts[name], facts[f"{name}_previous"]
            change = "Higher" if current > previous else "Lower" if current < previous else "Unchanged"
            summary = f"{change} estimated p95 in the last five minutes ({current:.3f} s vs {previous:.3f} s)."
            if topic == "latency" and facts.get("server_errors", 0) > 0:
                correlations.append("Server errors occurred in the same five-minute window.")
        else:
            summary = "Two five-minute windows with sufficient samples are needed to compare p95."
    elif topic == "cpu":
        if "api_cpu" in facts and "exporter_cpu" in facts:
            name = max(("api_cpu", "exporter_cpu"), key=facts.__getitem__)
            summary = ("OpsPilot and Node Exporter tied." if facts["api_cpu"] == facts["exporter_cpu"]
                       else f"{'OpsPilot' if name == 'api_cpu' else 'Node Exporter'} used more of the two measured processes.")
        else:
            summary = "Both OpsPilot and Node Exporter samples are needed to rank the measured processes."
    elif topic == "memory":
        summary = "Available RAM describes host memory headroom. Delivery p95 describes the same observation window."
        if "memory_available" in facts and "delivery_p95" in facts:
            correlations.append("The two readings are contemporaneous. A single window cannot establish a relationship.")
    elif topic == "disk":
        used = facts["disk_used"]
        summary = f"Root disk usage was {used:.1f}% against the {_DISK_THRESHOLD}% lab alert threshold."
    elif topic == "database":
        result = facts.get("postgres_reader")
        summary = {1: "The scoped PostgreSQL connection and query check passed.",
                   0: "The scoped PostgreSQL connection or query check failed."}.get(
                       result, "The scoped PostgreSQL reader has no current sample.")
    elif topic == "failure":
        latest = failures[0]
        summary = _FAILURE_MESSAGES[latest]
        if latest in {"scope_denied", "database_unavailable"}:
            causes.append(summary)
    elif topic == "errors":
        count = facts.get("server_errors")
        summary = f"Found {len(failures)} sampled failed investigations created in the last 30 minutes."
        if count is not None:
            summary += f" Prometheus estimated {count:.1f} HTTP 5xx responses in the last five minutes."
    else:
        summary = "Available evidence describes the API start. The pre-start window is limited to recent starts."
        if facts.get("api_start_changes", 0) > 0:
            summary = "Prometheus observed an API process start-time change in the last 30 minutes."
        if "server_errors_before_start" in facts and facts["server_errors_before_start"] > 0:
            correlations.append("Prometheus observed server errors in the five minutes before the latest start.")

    status = ("clarification" if topic is None else "insufficient_evidence" if not evidence
              else "partial" if missing else "observed")
    return Diagnosis(topic=topic, status=status, summary=summary, evidence=evidence, missing=missing,
                     correlations=correlations, confirmed_causes=causes)
