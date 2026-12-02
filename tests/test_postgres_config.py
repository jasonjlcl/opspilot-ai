import stat

import pytest
from httpx import ASGITransport, AsyncClient

from opspilot.api import create_app
from opspilot.delivery import DEMO_QUESTION


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_missing_postgres_setup_fails_without_falling_back_or_leaking_paths(tmp_path, monkeypatch):
    pytest.importorskip("psycopg")
    monkeypatch.setenv("OPSPILOT_DB_BACKEND", "postgres")
    monkeypatch.setenv("OPSPILOT_PG_SECRET_DIR", str(tmp_path / "empty"))
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        health = await client.get("/api/v1/health")
        response = await client.post("/api/v1/analysis/delivery", json={"question": DEMO_QUESTION})

    assert health.json()["mode"] == "postgres-fixtures"
    assert response.status_code == 503
    assert response.json() == {"detail": "The local PostgreSQL delivery reader is unavailable."}


def test_role_files_are_private_and_idempotent(tmp_path):
    pytest.importorskip("psycopg")
    from opspilot.bootstrap_postgres import prepare_secret_files

    directory = tmp_path / "role-files"
    prepare_secret_files(directory)
    expected = {"opspilot_admin", "opspilot_analyst", "opspilot_east_analyst"}
    files = {path.name: path for path in directory.iterdir()}
    assert set(files) == expected
    created = {name: path.stat() for name, path in files.items()}
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    for info in created.values():
        assert stat.S_IMODE(info.st_mode) == 0o600
        assert info.st_size > 32

    prepare_secret_files(directory)
    assert {name: path.stat().st_mtime_ns for name, path in files.items()} == {
        name: info.st_mtime_ns for name, info in created.items()
    }


@pytest.mark.parametrize(
    ("actor", "role", "hubs"),
    [
        ("analyst", "opspilot_analyst", ("north", "east", "west")),
        ("east-analyst", "opspilot_east_analyst", ("east",)),
    ],
)
def test_reader_selects_the_assigned_login_and_binds_scope(monkeypatch, actor, role, hubs):
    pytest.importorskip("psycopg")
    from opspilot.delivery_store import Principal
    from opspilot.postgres_store import POSTGRES_QUERY, PostgresDeliveryReader, PostgresSettings

    class RecordedConnection:
        read_only = False

        def __init__(self):
            self.commands = []

        def __enter__(self):
            return self

        def __exit__(self, *exception):
            return None

        def execute(self, statement, arguments=None):
            assert self.read_only
            self.commands.append((statement, arguments))
            return self

        def fetchall(self):
            return [("2025-11", "east", 400, 372, 8)]

    connection = RecordedConnection()

    def connect(settings, selected_role):
        assert selected_role == role
        return connection

    monkeypatch.setattr(PostgresSettings, "connect", connect)
    reader = PostgresDeliveryReader(PostgresSettings())
    result = reader(Principal(actor, "harbor-finch", hubs), ("2025-11", "2025-12"), hubs)

    assert [statement for statement, _ in connection.commands[:2]] == [
        "SET LOCAL statement_timeout = '2s'", "SET LOCAL lock_timeout = '500ms'",
    ]
    statement, arguments = connection.commands[-1]
    assert result.query == statement == POSTGRES_QUERY
    assert "FROM reporting.delivery_fact" in statement and statement.endswith("LIMIT 200")
    assert "%(organization)s" in statement and "harbor-finch" not in statement
    assert arguments["organization"] == "harbor-finch"
    assert arguments["before_month"] == "2025-11" and arguments["after_month"] == "2025-12"
    assert tuple(arguments[f"hub_{index}"] for index in (1, 2, 3)) == hubs + (None,) * (3 - len(hubs))
