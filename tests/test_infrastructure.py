"""Verify the normal AIOps entry point, fixed readers, and the authorization boundary."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import partial
from threading import Barrier, Event

import pytest
from fastapi.testclient import TestClient

from opspilot.api import create_app
from opspilot.infrastructure import Evidence, Prometheus, classify, explain
from opspilot.run_store import RunStore

local_client = partial(TestClient, base_url="http://127.0.0.1", client=("127.0.0.1", 5000))

URL = "/api/v1/infrastructure/investigations"
TOKEN = "fixture_token_for_infrastructure_tests_only_0123"
ADMIN = {"Authorization": f"Bearer {TOKEN}"}
NOW = datetime(2026, 12, 7, 8, tzinfo=timezone.utc)


@pytest.mark.parametrize(("question", "expected"), [
    ("Is the Linux server healthy?", "health"),
    ("Why has API latency increased?", "latency"),
    ("Which service is consuming the most CPU?", "cpu"),
    ("Is memory pressure affecting application performance?", "memory"),
    ("Is PostgreSQL available?", "database"),
    ("Why did an investigation fail?", "failure"),
    ("Summarize recent application errors.", "errors"),
    ("Has LLM inference become slower?", "inference"),
    ("Is disk usage approaching its configured threshold?", "disk"),
    ("What happened before the most recent service restart?", "restart"),
    ("What's for lunch?", None),
])
def test_routes_supported_questions(question, expected):
    assert classify(question) == expected


@pytest.fixture
def configured(tmp_path, monkeypatch):
    monkeypatch.delenv("OPSPILOT_AIOPS_PROMETHEUS_PORT", raising=False)
    token_file = tmp_path / "administrator.token"
    token_file.write_text(TOKEN + "\n")
    token_file.chmod(0o600)
    monkeypatch.setenv("OPSPILOT_AIOPS_TOKEN_FILE", str(token_file))
    return tmp_path / "runs.sqlite3"


def test_optional_diagnostics_and_private_credential(tmp_path, monkeypatch, configured):
    monkeypatch.delenv("OPSPILOT_AIOPS_TOKEN_FILE")
    with local_client(create_app(run_db_path=configured)) as client:
        assert client.get(URL, headers=ADMIN).status_code == 404
    bad = tmp_path / "shared-token"
    bad.write_text(TOKEN)
    bad.chmod(0o644)
    monkeypatch.setenv("OPSPILOT_AIOPS_TOKEN_FILE", str(bad))
    with pytest.raises(ValueError, match="private file"):
        create_app(run_db_path=configured)


def metric_fact(name, value, at):
    return Evidence(name=name, value=value, timestamp=at, timestamp_kind="query_evaluation", source="prometheus",
                    reference=f"fixed {name}", unit="fixture")


def test_rejects_fixture_admin_before_collection_and_saves_once_authorized(configured, monkeypatch):
    calls = []

    def read(_self, name, at):
        calls.append(name)
        return metric_fact(name, 1.0 if name == "api_scrape" else 0.0, at)

    monkeypatch.setattr(Prometheus, "read", read)
    app = create_app(run_db_path=configured)
    with local_client(app) as client:
        for headers in (
            {"X-OpsPilot-Actor": "admin"}, {"Authorization": "Bearer invalid"},
            {"Authorization": "Bearer " + "a" * 43},
        ):
            assert client.post(URL, json={"question": "Is PostgreSQL available?"}, headers=headers).status_code == 401
        assert calls == []
        assert client.get(URL, headers=ADMIN).json() == []
        payload = {"question": "Is PostgreSQL available? personal detail omitted"}
        created = client.post(URL, json=payload, headers=ADMIN)
        assert created.status_code == 201
        assert created.headers["Cache-Control"] == "no-store"
        snapshot = created.json()
        diagnosis = snapshot["diagnosis"]
        assert diagnosis["topic"] == "database"
        assert diagnosis["evidence"][0]["value"] == 0.0
        assert diagnosis["confirmed_causes"] == []
        assert "failed" in diagnosis["summary"]
        detail = f"{URL}/{snapshot['investigation_id']}"
        assert client.get(detail).status_code == 401
        assert client.get(URL, headers={"X-OpsPilot-Actor": "admin"}).status_code == 401
        denied_origin = {**ADMIN, "Origin": "https://example.invalid"}
        assert client.get(detail, headers=denied_origin).status_code == 403

    with local_client(create_app(run_db_path=configured)) as restarted:
        assert restarted.get(detail, headers=ADMIN).json() == snapshot
        assert restarted.get(URL, headers=ADMIN).json() == [snapshot]
    assert calls == ["postgres_reader", "api_scrape"]
    assert b"personal detail omitted" not in configured.read_bytes()
    assert TOKEN.encode() not in configured.read_bytes()


def test_missing_data_and_unsupported_question(configured, monkeypatch):
    calls = []

    def read(_self, name, at):
        calls.append(name)
        return None

    monkeypatch.setattr(Prometheus, "read", read)
    with local_client(create_app(run_db_path=configured)) as client:
        unknown = client.post(URL, json={"question": "Unrecognized prompt"}, headers=ADMIN)
        assert unknown.json()["diagnosis"]["status"] == "clarification"
        assert calls == []
        dry = client.post(URL, json={"question": "Has inference become slower?"}, headers=ADMIN)
        assert dry.json()["diagnosis"]["status"] == "insufficient_evidence"
        assert dry.json()["diagnosis"]["missing"] == ["inference_p95", "model_fallbacks", "inference_p95_previous"]
        invalid = client.post(URL, json={"question": "CPU", "promql": "arbitrary"}, headers=ADMIN)
        assert invalid.status_code == 422
        assert len(client.get(URL, headers=ADMIN).json()) == 2


def test_diagnostic_slots_reject_overload_and_release(configured, monkeypatch):
    active = Barrier(3)
    release = Event()

    def read(_self, name, at):
        active.wait(timeout=5)
        assert release.wait(5)
        return metric_fact(name, 15.0, at)

    monkeypatch.setattr(Prometheus, "read", read)
    with local_client(create_app(run_db_path=configured)) as client, ThreadPoolExecutor(2) as pool:
        def diagnose():
            return client.post(URL, json={"question": "How full is disk storage?"}, headers=ADMIN)

        first, second = pool.submit(diagnose), pool.submit(diagnose)
        try:
            active.wait(timeout=5)
            refused = diagnose()
            assert refused.status_code == 429 and refused.headers["Retry-After"] == "2"
        finally:
            release.set()
        assert first.result(5).status_code == second.result(5).status_code == 201
        unused = client.post(URL, json={"question": "Unrecognized prompt"}, headers=ADMIN)
        assert unused.status_code == 201


def test_journal_returns_only_approved_recent_failure_codes(configured, monkeypatch):
    def unexpected(*args):
        pytest.fail("The failure workflow should read the local journal only.")

    monkeypatch.setattr(Prometheus, "read", unexpected)
    with local_client(create_app(run_db_path=configured)) as client:
        store = RunStore(configured)
        for key, error, ago in [("earlier", "analysis_failed", 1), ("approved", "database_unavailable", 0),
                                ("raw", "unapproved message to suppress", 0), ("old", "scope_denied", 35)]:
            run = store.create("east-analyst", key, "Raw business question")
            at = datetime.now(timezone.utc) - timedelta(minutes=ago)
            with store.connect() as db:
                db.execute("UPDATE delivery_runs SET created_at = ?, status = 'failed', error = ? WHERE run_id = ?",
                           (at.isoformat(), error, run.run_id))
        result = client.post(URL, json={"question": "Why did an investigation fail?"}, headers=ADMIN).json()
        diagnosis = result["diagnosis"]
        assert [item["value"] for item in diagnosis["evidence"]] == ["database_unavailable", "analysis_failed"]
        assert diagnosis["confirmed_causes"] == ["The worker recorded an unavailable data dependency."]
        assert diagnosis["evidence"][0]["timestamp_kind"] == "workflow_created"
        assert "Raw business question" not in json.dumps(result)
        assert "unapproved message" not in json.dumps(result)


def test_latency_increase_and_error_are_observations_not_a_cause():
    evidence = [metric_fact("delivery_p95", 0.30, NOW), metric_fact("server_errors", 1.0, NOW),
                metric_fact("delivery_p95_previous", 0.12, NOW - timedelta(minutes=5))]
    result = explain("latency", evidence, [])
    assert result.summary.startswith("Higher estimated p95")
    assert result.correlations and result.confirmed_causes == []


@pytest.mark.parametrize("value", ["+Inf", "NaN", "plain text", None])
def test_prometheus_rejects_invalid_samples(monkeypatch, value):
    class Reply:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, limit):
            assert limit == 32_769
            return json.dumps({"status": "success", "data": {"resultType": "vector", "result": [
                {"value": [NOW.timestamp(), value]},
            ]}}).encode()

    class Connection:
        def __init__(self, host, port, *, timeout):
            assert (host, port, timeout) == ("127.0.0.1", 9090, 1.5)

        def request(self, method, path):
            assert method == "GET" and path.startswith("/api/v1/query?")

        def getresponse(self):
            return Reply()

        def close(self):
            pass

    monkeypatch.setattr("opspilot.infrastructure.HTTPConnection", Connection)
    assert Prometheus().read("disk_used", NOW) is None
