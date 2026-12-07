"""Exercise an opt-in scrape through the API without exposing request payloads."""

import pytest
from fastapi.testclient import TestClient

from opspilot.api import create_app
from opspilot.delivery import DEMO_QUESTION


def test_metrics_are_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv("OPSPILOT_PROMETHEUS", raising=False)
    with TestClient(create_app(run_db_path=tmp_path / "off.sqlite"), base_url="http://localhost",
                    client=("127.0.0.1", 50000)) as client:
        assert client.get("/metrics").status_code == 404


def test_scrape_counts_routes_and_terminal_work_without_identifiers(tmp_path, monkeypatch):
    pytest.importorskip("prometheus_client")
    monkeypatch.setenv("OPSPILOT_PROMETHEUS", "1")
    monkeypatch.setenv("OPSPILOT_DB_BACKEND", "fixture")
    monkeypatch.setenv("OPSPILOT_INTENT_MODE", "fixture")
    monkeypatch.setenv("OPSPILOT_POLICY_MODE", "fixture")
    with TestClient(create_app(run_db_path=tmp_path / "on.sqlite"), base_url="http://localhost",
                    client=("127.0.0.1", 50000)) as client:
        submit = client.post("/api/v1/runs", json={"question": DEMO_QUESTION},
                             headers={"Idempotency-Key": "metrics-test"})
        assert submit.status_code == 202
        run_id = submit.json()["run_id"]
        assert client.get(f"/api/v1/runs/{run_id}/events").status_code == 200
        assert client.get(f"/api/v1/runs/{run_id}").status_code == 200
        assert client.get("/unexpected-request-marker").status_code == 404
        report = client.get("/metrics")
        assert report.status_code == 200
        assert 'opspilot_workflow_outcomes_total{outcome="complete",workflow="investigation"} 1.0' in report.text
        assert 'opspilot_http_requests_total{route="/api/v1/runs/{run_id}",status_class="2xx"} 1.0' in report.text
        assert 'opspilot_http_requests_total{route="unmatched",status_class="4xx"} 1.0' in report.text
        assert "opspilot_postgres_up" not in report.text
        for value in (run_id, "metrics-test", "unexpected-request-marker", DEMO_QUESTION):
            assert value not in report.text
        assert client.get("/metrics", headers={"Origin": "https://example.invalid"}).status_code == 403
