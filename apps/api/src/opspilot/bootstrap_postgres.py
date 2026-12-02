"""Prepare local PostgreSQL role files and initialize the synthetic delivery schema."""

import argparse
import os
from importlib.resources import files
from pathlib import Path
from secrets import token_urlsafe
from tempfile import NamedTemporaryFile

from psycopg import Error, sql

from .fixtures import DATASET, shipments
from .postgres_store import ADMIN_ROLE, READER_ROLES, PostgresSettings

_SCHEMA_VERSION = "001_delivery"
_SEED_SHIPMENT = """
INSERT INTO opspilot_data.shipments
    (shipment_id, org_id, hub_id, promised_at, delivered_at, status, delay_reason)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (shipment_id) DO UPDATE
SET org_id = EXCLUDED.org_id,
    hub_id = EXCLUDED.hub_id,
    promised_at = EXCLUDED.promised_at,
    delivered_at = EXCLUDED.delivered_at,
    status = EXCLUDED.status,
    delay_reason = EXCLUDED.delay_reason
"""


def prepare_secret_files(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_mode & 0o077:
        raise ValueError("Use a private directory for local PostgreSQL role files")
    for role in (ADMIN_ROLE, *READER_ROLES.values()):
        path = directory / role
        if path.exists():
            continue
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as secret:
            temporary = Path(secret.name)
            secret.write(token_urlsafe(32) + "\n")
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        finally:
            temporary.unlink()


def bootstrap(settings: PostgresSettings) -> int:
    schema = files("opspilot").joinpath("data", _SCHEMA_VERSION + ".sql").read_text(encoding="utf-8")
    fixture = shipments()
    with settings.connect(ADMIN_ROLE) as connection:
        connection.execute("SET LOCAL lock_timeout = '5s'")
        connection.execute("SELECT pg_advisory_xact_lock(20251201)")
        connection.execute("CREATE SCHEMA IF NOT EXISTS opspilot_setup")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS opspilot_setup.applied_migrations (
                version text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        applied = connection.execute(
            "SELECT 1 FROM opspilot_setup.applied_migrations WHERE version = %s",
            (_SCHEMA_VERSION,),
        ).fetchone()
        if not applied:
            connection.execute(schema)
            connection.execute(
                "INSERT INTO opspilot_setup.applied_migrations (version) VALUES (%s)",
                (_SCHEMA_VERSION,),
            )

        for role in READER_ROLES.values():
            verifier = connection.pgconn.encrypt_password(
                settings.password(role).encode(), role.encode(), b"scram-sha-256",
            ).decode("ascii")
            connection.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(verifier),
                )
            )
        with connection.cursor() as cursor:
            cursor.executemany(
                _SEED_SHIPMENT,
                (
                    (
                        row.shipment_id, row.organization, row.hub, row.promised_at,
                        row.delivered_at, row.status, row.delay_reason,
                    )
                    for row in fixture
                ),
            )
    return len(fixture)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-secrets", action="store_true", help="create local role files without connecting")
    args = parser.parse_args()
    try:
        settings = PostgresSettings.from_env()
        if args.prepare_secrets:
            prepare_secret_files(settings.secret_dir)
            print("Local PostgreSQL role files are ready.")
        else:
            print(f"PostgreSQL initialized with {bootstrap(settings)} rows from {DATASET}.")
    except Error as exc:
        # Keep connection details and credential material out of terminal output.
        sqlstate = exc.sqlstate or "unavailable"
        raise SystemExit(f"PostgreSQL initialization failed ({sqlstate}). Check the local service and role files.") from None
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Cannot prepare PostgreSQL setup: {exc}") from None


if __name__ == "__main__":
    main()
