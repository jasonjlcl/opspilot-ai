import asyncio
import os

import pytest
from httpx import ASGITransport, AsyncClient

from opspilot.api import create_app
from opspilot.delivery import DEMO_QUESTION

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def settings():
    if os.environ.get("OPSPILOT_TEST_POSTGRES") != "1":
        pytest.skip("Requires an initialized local PostgreSQL database")
    from opspilot.postgres_store import PostgresSettings

    return PostgresSettings.from_env()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_postgres_api_matches_fixture_and_exposes_the_postgres_query(settings, monkeypatch):
    monkeypatch.setenv("OPSPILOT_DB_BACKEND", "postgres")
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        for actor, expected_on_time, denominator in (
            ("analyst", (930, 860), 1000),
            ("east-analyst", (372, 312), 400),
        ):
            response = await client.post(
                "/api/v1/analysis/delivery",
                json={"question": DEMO_QUESTION},
                headers={"X-OpsPilot-Actor": actor},
            )
            assert response.status_code == 200
            result = response.json()
            assert [row["on_time"] for row in result["observations"]] == list(expected_on_time)
            assert [row["eligible"] for row in result["observations"]] == [denominator] * 2
            assert "FROM reporting.delivery_fact" in result["evidence"]["query"]

        denied = await client.post(
            "/api/v1/analysis/delivery",
            json={"question": "Compare North Hub on-time deliveries in November and December."},
            headers={"X-OpsPilot-Actor": "east-analyst"},
        )
        assert denied.status_code == 403


@pytest.mark.anyio
async def test_postgres_run_worker_uses_the_scoped_reader(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("OPSPILOT_DB_BACKEND", "postgres")
    app = create_app(run_db_path=tmp_path / "runs.sqlite3")
    headers = {"X-OpsPilot-Actor": "east-analyst", "Idempotency-Key": "postgres-delivery"}

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            submitted = await client.post(
                "/api/v1/runs", json={"question": DEMO_QUESTION}, headers=headers,
            )
            assert submitted.status_code == 202
            target = "/api/v1/runs/" + submitted.json()["run_id"]
            async with asyncio.timeout(5):
                events = await client.get(target + "/events", headers=headers)
            assert "event: run.completed" in events.text
            snapshot = await client.get(target, headers=headers)
            assert snapshot.status_code == 200
            result = snapshot.json()["result"]
            assert [row["on_time"] for row in result["observations"]] == [372, 312]
            assert [row["eligible"] for row in result["observations"]] == [400, 400]
            assert "FROM reporting.delivery_fact" in result["evidence"]["query"]


def test_postgres_view_enforces_organization_and_hub_without_app_filters(settings):
    pairs = {
        "opspilot_analyst": [
            ("harbor-finch", "east", 800),
            ("harbor-finch", "north", 600),
            ("harbor-finch", "west", 600),
        ],
        "opspilot_east_analyst": [("harbor-finch", "east", 800)],
    }
    for role, expected in pairs.items():
        with settings.connect(role) as connection:
            assert connection.execute("SHOW transaction_read_only").fetchone() == ("on",)
            assert connection.execute("""
                SELECT org_id, hub_id, COUNT(*) FROM reporting.delivery_fact
                GROUP BY org_id, hub_id ORDER BY org_id, hub_id
            """).fetchall() == expected


def test_postgres_reader_cannot_see_raw_rows_write_or_assume_broader_role(settings):
    from psycopg.errors import InsufficientPrivilege

    with settings.connect("opspilot_east_analyst") as connection:
        connection.read_only = False
        with pytest.raises(InsufficientPrivilege), connection.transaction():
            connection.execute("SELECT shipment_id FROM opspilot_data.shipments")
        with pytest.raises(InsufficientPrivilege), connection.transaction():
            connection.execute("SET ROLE opspilot_analyst")
        with pytest.raises(InsufficientPrivilege), connection.transaction():
            connection.execute("UPDATE reporting.delivery_fact SET delay_reason = NULL WHERE FALSE")
        assert connection.execute("""
            SELECT has_table_privilege('reporting.delivery_fact', 'INSERT'),
                   has_database_privilege(current_database(), 'TEMPORARY')
        """).fetchone() == (False, False)


def test_postgres_bootstrap_is_repeatable(settings):
    from opspilot.bootstrap_postgres import bootstrap

    assert bootstrap(settings) == 2004
    with settings.connect("opspilot_analyst") as connection:
        assert connection.execute("SELECT COUNT(*) FROM reporting.delivery_fact").fetchone() == (2000,)
