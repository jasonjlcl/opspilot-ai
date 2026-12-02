import asyncio
import csv
from io import StringIO

import pytest
from httpx import ASGITransport, AsyncClient

from opspilot import delivery
from opspilot.api import create_app
from opspilot.delivery_store import Principal
from opspilot.run_store import RunStore

_RUNS = "/api/v1/runs"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_delivery_reports_recheck_ownership_grants_and_citations(tmp_path, monkeypatch):
    app = create_app(run_db_path=tmp_path / "reports.sqlite3")
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            question = f"{delivery.DEMO_QUESTION}; What is the warehouse escalation rule?"
            created = await client.post(_RUNS, json={"question": question}, headers={"Idempotency-Key": "report"})
            assert created.status_code == 202
            run_id = created.json()["run_id"]
            path = f"{_RUNS}/{run_id}"
            async with asyncio.timeout(5):
                assert "run.completed" in (await client.get(path + "/events")).text
            for actor in ("east-analyst", "east-manager", "administrator", "other-org-analyst"):
                identity = {"X-OpsPilot-Actor": actor, "Last-Event-ID": "1"}
                for route in (path, path + "/events", path + "/report?format=csv", path + "/report?format=html"):
                    assert (await client.get(route, headers=identity)).status_code == 404

            csv_response = await client.get(path + "/report?format=csv")
            assert csv_response.status_code == 200 and csv_response.headers["content-type"].startswith("text/csv")
            assert csv_response.headers["cache-control"] == "no-store"
            assert csv_response.headers["content-disposition"] == f'attachment; filename="opspilot-{run_id}.csv"'
            rows = list(csv.DictReader(StringIO(csv_response.text)))
            assert [(row["month"], row["on_time"], row["eligible"]) for row in rows] == [
                ("2025-11", "930", "1000"), ("2025-12", "860", "1000"),
            ]
            assert all(row["dataset"] == "harbor-finch-v1" and row["run_id"] == run_id for row in rows)
            html_path = path + "/report?format=html"
            report = await client.get(html_path)
            assert report.status_code == 200 and report.headers["content-type"].startswith("text/html")
            assert "WH-003 v1 §4" in report.text and "110%" in report.text
            assert "<table>" in report.text and "FROM delivery_fact" in report.text

            monkeypatch.setattr("opspilot.api.resolve_citation", lambda *_: None)
            redacted = await client.get(html_path)
            assert redacted.status_code == 200 and "WH-003" not in redacted.text

            principal = delivery.delivery_principal("analyst")
            monkeypatch.setitem(delivery._PRINCIPALS, principal.actor, Principal(
                principal.actor, principal.organization, ("east",),
            ))
            assert (await client.get(html_path)).status_code == 404
            assert (await client.get(path + "/events")).status_code == 404
            assert (await client.get(_RUNS)).json() == []

            monkeypatch.setitem(delivery._PRINCIPALS, principal.actor, Principal(
                principal.actor, "other-organization", principal.hubs,
            ))
            assert (await client.get(path + "/report")).status_code == 404
            assert (await client.get(_RUNS)).json() == []


@pytest.mark.anyio
async def test_running_event_stream_closes_when_the_fixture_actor_loses_access(tmp_path, monkeypatch):
    path = tmp_path / "stream.sqlite3"
    store = RunStore(path)
    store.initialize()
    run = store.create("analyst", "stream-revocation", delivery.DEMO_QUESTION)
    events_after = RunStore.events_after

    def revoke_after_first_batch(self, actor, run_id, cursor):
        batch = events_after(self, actor, run_id, cursor)
        monkeypatch.delitem(delivery._PRINCIPALS, actor)
        return batch

    monkeypatch.setattr(RunStore, "events_after", revoke_after_first_batch)
    app = create_app(run_db_path=path)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        endpoint = f"{_RUNS}/{run.run_id}/events"
        async with asyncio.timeout(3):
            opened = await client.get(endpoint)
        assert opened.status_code == 200 and "event: run.queued" in opened.text
        assert (await client.get(endpoint, headers={"Last-Event-ID": "1"})).status_code == 404


@pytest.mark.anyio
async def test_demo_requires_a_loopback_peer_and_local_browser_origin(tmp_path):
    app = create_app(run_db_path=tmp_path / "local.sqlite3")
    url = "/api/v1/health"
    remote = ASGITransport(app=app, client=("192.0.2.10", 12345))
    async with AsyncClient(transport=remote, base_url="http://localhost") as client:
        assert (await client.get(url)).status_code == 403
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        assert (await client.get(url, headers={"Origin": "http://127.0.0.1:15173"})).status_code == 200
        assert (await client.get(url, headers={"Host": "example.invalid"})).status_code == 400
        denied = await client.post(
            _RUNS, json={"question": delivery.DEMO_QUESTION},
            headers={"Origin": "https://example.invalid", "Idempotency-Key": "invalid"},
        )
        assert denied.status_code == 403


@pytest.mark.anyio
async def test_capacity_uses_scoped_dated_readings_before_policy_lookup(tmp_path):
    app = create_app(run_db_path=tmp_path / "capacity.sqlite3")
    east = {"X-OpsPilot-Actor": "east-analyst"}
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            for key, question, picked_event in (
                ("east", "How busy was East Hub on Dec 15?", "capacity.query_completed"),
                ("denied", "How busy was North Hub on Dec 15?", "run.failed"),
                ("invalid", "How busy was East Hub on Feb 30?", "run.completed"),
            ):
                created = await client.post(_RUNS, json={"question": question}, headers={**east, "Idempotency-Key": key})
                assert created.status_code == 202
                path = f"{_RUNS}/{created.json()['run_id']}"
                async with asyncio.timeout(5):
                    events = await client.get(path + "/events", headers=east)
                assert f"event: {picked_event}" in events.text
                saved = (await client.get(path, headers=east)).json()
                if key == "east":
                    evidence = saved["result"]["capacity"]
                    assert evidence["scope"] == ["east"] and "FROM sort_capacity" in evidence["query"]
                    assert [(row["day"], row["utilization_percent"]) for row in evidence["readings"]] == [
                        ("2025-12-15", 120.0),
                    ]
                else:
                    assert "capacity.query_completed" not in events.text
                    if key == "denied":
                        assert saved["error"] == "scope_denied" and saved["result"] is None
                    else:
                        assert saved["result"]["status"] == "clarification"
