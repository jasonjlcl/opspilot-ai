"""Read delivery facts using the database login assigned to the demo actor."""

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

import psycopg

from .delivery_store import (
    DELIVERY_QUERY,
    Cohort,
    DeliveryRows,
    DeliveryStoreUnavailable,
    Principal,
    delivery_bindings,
)
from .fixtures import Hub

ADMIN_ROLE = "opspilot_admin"
READER_ROLES = {"analyst": "opspilot_analyst", "east-analyst": "opspilot_east_analyst"}
POSTGRES_QUERY = re.sub(
    r":([a-z_][a-z_0-9]*)",
    r"%(\1)s",
    DELIVERY_QUERY.replace("FROM delivery_fact", "FROM reporting.delivery_fact"),
) + "\nLIMIT 200"


@dataclass(frozen=True, slots=True)
class PostgresSettings:
    port: int = 55432
    secret_dir: Path = Path(".opspilot-secrets")

    @classmethod
    def from_env(cls) -> "PostgresSettings":
        port = int(os.environ.get("OPSPILOT_PG_PORT", "55432"))
        if not 1 <= port <= 65535:
            raise ValueError("OPSPILOT_PG_PORT must be a valid TCP port")
        return cls(
            port=port,
            secret_dir=Path(os.environ.get("OPSPILOT_PG_SECRET_DIR", ".opspilot-secrets")),
        )

    def password(self, role: str) -> str:
        path = self.secret_dir / role
        mode = path.lstat().st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise ValueError("PostgreSQL role files must be private regular files")
        password = path.read_text(encoding="utf-8").strip()
        if not password:
            raise ValueError("The PostgreSQL role password file is empty")
        return password

    def connect(self, role: str) -> psycopg.Connection:
        return psycopg.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=self.port,
            dbname="opspilot",
            user=role,
            password=self.password(role),
            connect_timeout=3,
            sslmode="disable",
            gssencmode="disable",
            options="-c search_path=pg_catalog",
        )


@dataclass(frozen=True, slots=True)
class PostgresDeliveryReader:
    settings: PostgresSettings

    def __call__(
        self, principal: Principal, months: tuple[str, str], hubs: tuple[Hub, ...]
    ) -> DeliveryRows:
        role = READER_ROLES[principal.actor]
        bindings = delivery_bindings(principal.organization, months, hubs)
        try:
            with self.settings.connect(role) as connection:
                connection.read_only = True
                connection.execute("SET LOCAL statement_timeout = '2s'")
                connection.execute("SET LOCAL lock_timeout = '500ms'")
                rows = connection.execute(POSTGRES_QUERY, bindings).fetchall()
        except (OSError, ValueError, psycopg.Error) as exc:
            raise DeliveryStoreUnavailable from exc
        return DeliveryRows(POSTGRES_QUERY, [Cohort(*row) for row in rows])
