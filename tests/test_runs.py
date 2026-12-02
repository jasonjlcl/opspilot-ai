import asyncio
import json
import re
from datetime import datetime, timedelta
from stat import S_IMODE

import pytest
from httpx import ASGITransport, AsyncClient
from langsmith import tracing_context
from langsmith.utils import tracing_is_enabled

from opspilot.api import create_app
from opspilot.delivery import DEMO_QUESTION, analyze_delivery
from opspilot.delivery_graph import run_delivery_graph
from opspilot.delivery_store import delivery_cohorts
from opspilot.ollama import DeliveryIntent, OllamaError
from opspilot.run_store import RunQueueFull, RunStore

_RUNS = "/api/v1/runs"
_EAST = {"X-OpsPilot-Actor": "east-analyst"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def run_client(tmp_path, anyio_backend):
    app = create_app(run_db_path=tmp_path / "runs.sqlite3")
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as session:
            yield session


async def submit(client, question, key, actor=None):
    headers = {"Idempotency-Key": key, **(actor or {})}
    response = await client.post(_RUNS, headers=headers, json={"question": question})
    assert response.status_code == 202, response.text
    return _RUNS + "/" + response.json()["run_id"]


@pytest.mark.anyio
async def test_durable_run_survives_duplicate_submit_and_replays_after_event_cursor(run_client):
    first, retry = await asyncio.gather(
        submit(run_client, DEMO_QUESTION, "delivery-nov-dec"),
        submit(run_client, DEMO_QUESTION, "delivery-nov-dec"),
    )
    assert first == retry
    async with asyncio.timeout(5):
        stream = await run_client.get(first + "/events")

    assert stream.headers["content-type"].startswith("text/event-stream")
    assert re.findall(r"^event: ([\w.]+)", stream.text, flags=re.MULTILINE) == [
        "run.queued", "run.started", "delivery.intent_resolved", "delivery.query_validated",
        "delivery.query_completed", "delivery.analysis_ready", "run.completed",
    ]
    assert re.findall(r"^id: (\d+)", stream.text, flags=re.MULTILINE) == ["1", "2", "3", "4", "5", "6", "7"]

    resumed = await run_client.get(first + "/events", headers={"Last-Event-ID": "4"})
    assert re.findall(r"^event: ([\w.]+)", resumed.text, flags=re.MULTILINE) == [
        "delivery.query_completed", "delivery.analysis_ready", "run.completed",
    ]
    assert re.findall(r"^id: (\d+)", resumed.text, flags=re.MULTILINE) == ["5", "6", "7"]
    caught_up = await run_client.get(first + "/events", headers={"Last-Event-ID": "7"})
    assert "event:" not in caught_up.text

    snapshot = (await run_client.get(first)).json()
    assert snapshot["status"] == "completed"
    assert snapshot["result"]["change_pp"] == -7.0
    baseline = await run_client.post("/api/v1/analysis/delivery", json={"question": DEMO_QUESTION})
    assert snapshot["result"] == baseline.json()
    history = (await run_client.get(_RUNS)).json()
    assert [(item["run_id"], item["status"]) for item in history] == [(snapshot["run_id"], "completed")]
    assert "result" not in history[0]


@pytest.mark.anyio
async def test_same_key_for_a_new_question_conflicts_and_is_scoped_to_its_actor(run_client):
    first = await submit(run_client, DEMO_QUESTION, "same-key")
    conflict = await run_client.post(
        _RUNS, headers={"Idempotency-Key": "same-key"}, json={"question": "Why did it drop?"},
    )
    assert conflict.status_code == 409

    east = await submit(run_client, "Why did it drop?", "same-key", _EAST)
    assert first != east
    assert (await run_client.get(first, headers=_EAST)).status_code == 404
    assert (await run_client.get(first + "/events", headers=_EAST)).status_code == 404
    assert [item["run_id"] for item in (await run_client.get(_RUNS, headers=_EAST)).json()] == [
        east.rsplit("/", 1)[1]
    ]
    async with asyncio.timeout(5):
        events = await run_client.get(east + "/events", headers=_EAST)
    assert "run.completed" in events.text
    assert "delivery.query_validated" not in events.text
    result = (await run_client.get(east, headers=_EAST)).json()["result"]
    assert result["status"] == "clarification"
    assert result["evidence"] is None


@pytest.mark.anyio
async def test_out_of_scope_run_records_failure_without_result(run_client):
    target = await submit(
        run_client, "Compare North Hub on-time delivery for November and December.", "denied", _EAST,
    )
    async with asyncio.timeout(5):
        events = await run_client.get(target + "/events", headers=_EAST)
    assert "run.failed" in events.text
    assert "delivery.query_validated" not in events.text
    run = (await run_client.get(target, headers=_EAST)).json()
    assert run["status"] == "failed"
    assert run["error"] == "scope_denied"
    assert run["result"] is None


@pytest.mark.anyio
@pytest.mark.parametrize(("sink_available", "with_policy"), [(True, False), (False, False), (True, True)])
async def test_delivery_metrics_keep_the_saved_result_and_exclude_question_text(
    tmp_path, anyio_backend, monkeypatch, caplog, sink_available, with_policy,
):
    path = tmp_path / "workflow-metrics.jsonl"
    target = tmp_path / "untouched.jsonl"
    if not sink_available:
        target.write_text("existing content\n")
        path.symlink_to(target)
    monkeypatch.setenv("OPSPILOT_METRICS_FILE", str(path))
    app = create_app(run_db_path=tmp_path / "metrics-runs.sqlite3")
    marker = "DEMO_ONLY_CASE"
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            question = f"{DEMO_QUESTION} {marker}"
            if with_policy:
                question += "; What is the warehouse escalation rule?"
            run_url = await submit(client, question, "metrics-test")
            async with asyncio.timeout(5):
                stream = await client.get(run_url + "/events")
            assert "event: run.completed" in stream.text
            snapshot = (await client.get(run_url)).json()

    assert snapshot["result"]["change_pp"] == -7.0
    if not sink_available:
        assert target.read_text() == "existing content\n"
        assert caplog.messages == ["Local workflow metrics unavailable"]
        return

    raw = path.read_text()
    assert marker not in raw
    assert S_IMODE(path.stat().st_mode) == 0o600
    record = json.loads(raw)
    assert set(record) == {"version", "recorded_at", "workflow", "run_id", "outcome", "elapsed_ms", "stages"}
    assert record["version"] == 1
    assert record["workflow"] == "delivery_investigation"
    assert record["run_id"] == snapshot["run_id"]
    assert record["outcome"] == "complete"
    assert datetime.fromisoformat(record["recorded_at"]).utcoffset() == timedelta(0)
    expected_stages = [
        "delivery.intent_resolved", "delivery.query_validated", "delivery.query_completed", "delivery.analysis_ready",
    ]
    if with_policy:
        expected_stages.extend(["policy.lookup_started", "policy.lookup_completed"])
        assert snapshot["result"]["policy"]["citation"]["excerpt"] not in raw
    assert [stage["event"] for stage in record["stages"]] == expected_stages
    assert all(set(stage) == {"event", "offset_ms"} for stage in record["stages"])
    offsets = [0, *(stage["offset_ms"] for stage in record["stages"]), record["elapsed_ms"]]
    assert offsets == sorted(offsets)


@pytest.mark.anyio
@pytest.mark.parametrize(("model_result", "event", "completed"), [
    ("delivery_comparison", "model_confirmed", True),
    ("clarification", "model_clarification", False),
    (None, "model_fallback", True),
])
async def test_opt_in_ollama_run_preserves_the_scoped_plan(
    tmp_path, anyio_backend, monkeypatch, model_result, event, completed,
):
    calls = []

    def local_model(question, *, cpu_only):
        calls.append((question, cpu_only))
        if model_result is None:
            raise OllamaError("simulated local timeout")
        return DeliveryIntent(intent=model_result), {
            "model": "qwen3:4b", "input_tokens": 172, "output_tokens": 11,
            "intent": model_result, "round_trip_ms": 82.0, "ollama_total_ms": 78.0, "ollama_load_ms": 2.0,
        }

    monkeypatch.setenv("OPSPILOT_INTENT_MODE", "ollama")
    monkeypatch.setenv("OPSPILOT_OLLAMA_CPU", "1")
    metrics = tmp_path / "model-timings.jsonl"
    monkeypatch.setenv("OPSPILOT_METRICS_FILE", str(metrics))
    monkeypatch.setattr("opspilot.api.classify_delivery", local_model)
    app = create_app(run_db_path=tmp_path / "local-model.sqlite3")
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            allowed = await submit(client, DEMO_QUESTION, "model-allowed", _EAST)
            denied = await submit(client, "Compare last month's on-time delivery across all hubs.", "model-denied", _EAST)
            async with asyncio.timeout(5):
                allowed_events = await client.get(allowed + "/events", headers=_EAST)
                denied_events = await client.get(denied + "/events", headers=_EAST)
            assert "event: delivery.model_checking" in allowed_events.text
            assert f"event: delivery.{event}" in allowed_events.text
            assert ("event: delivery.query_completed" in allowed_events.text) is completed
            assert "delivery.model_" not in denied_events.text
            assert "delivery.query_completed" not in denied_events.text
            assert "event: run.failed" in denied_events.text
            result = (await client.get(allowed, headers=_EAST)).json()["result"]
            if completed:
                assert result["evidence"]["scope"] == ["east"]
                assert [row["on_time"] for row in result["observations"]] == [372, 312]
            else:
                assert result["status"] == "clarification"
                assert result["evidence"] is None
    assert calls == [(DEMO_QUESTION, True)]
    records = {record["run_id"]: record for record in map(json.loads, metrics.read_text().splitlines())}
    assert "model_usage" not in records[denied.rsplit("/", 1)[1]]
    model_record = records[allowed.rsplit("/", 1)[1]]
    if model_result is None:
        assert "model_usage" not in model_record
    else:
        assert model_record["model_usage"] == {"model": "qwen3:4b", "input_tokens": 172, "output_tokens": 11}


def test_delivery_graph_disables_external_tracing_inside_an_enabled_context(monkeypatch):
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:1")
    monkeypatch.setenv("LANGSMITH_API_KEY", "unused-test-key")

    def read_without_tracing(principal, months, hubs):
        assert tracing_is_enabled() is False
        return delivery_cohorts(principal, months, hubs)

    with tracing_context(enabled=True):
        result = run_delivery_graph(
            DEMO_QUESTION, "analyst", reader=read_without_tracing, publish=lambda event: None,
        )
        assert tracing_is_enabled() is True
    assert result.change_pp == -7.0


def test_reclaimed_run_survives_reopen_and_rejects_a_stale_worker(tmp_path):
    path = tmp_path / "runs.sqlite3"
    store = RunStore(path)
    store.initialize()
    new = store.create("analyst", "retry", DEMO_QUESTION)
    original = store.claim(now=10)
    assert original is not None

    reopened = RunStore(path)
    reopened.initialize()
    assert reopened.claim(now=11) is None
    recovered = reopened.claim(now=45)
    assert recovered is not None and recovered.run_id == new.run_id and recovered.attempt == 2
    assert not store.record_progress(original, "delivery.query_completed")
    assert reopened.record_progress(recovered, "delivery.query_validated")
    assert not store.finish(original, error="analysis_failed")
    assert reopened.finish(recovered, result=analyze_delivery(DEMO_QUESTION))

    events, terminal = reopened.events_after("analyst", new.run_id, 0)
    assert terminal
    assert [event.event for event in events] == [
        "run.queued", "run.started", "run.restarted", "delivery.query_validated", "run.completed",
    ]


def test_queue_limit_does_not_block_an_idempotent_retry(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    store.initialize()
    first = store.create("analyst", "first", DEMO_QUESTION)
    for index in range(19):
        store.create("analyst", f"queued-{index}", DEMO_QUESTION)

    assert store.create("analyst", "first", DEMO_QUESTION).run_id == first.run_id
    with pytest.raises(RunQueueFull):
        store.create("east-analyst", "extra", DEMO_QUESTION)
