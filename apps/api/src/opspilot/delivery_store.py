"""Fixed delivery query and the default in-memory fixture reader."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass

from .fixtures import Hub, shipments

DELIVERY_QUERY = """SELECT cohort_month, hub_id,
       COUNT(*) AS eligible,
       SUM(CASE WHEN delivered_at <= promised_at THEN 1 ELSE 0 END) AS on_time,
       SUM(CASE
           WHEN delivered_at > promised_at AND delay_reason = 'sorting_backlog'
           THEN 1 ELSE 0
       END) AS sorting_backlog
FROM delivery_fact
WHERE org_id = :organization
  AND cohort_month IN (:before_month, :after_month)
  AND hub_id IN (:hub_1, :hub_2, :hub_3)
GROUP BY cohort_month, hub_id
ORDER BY cohort_month, hub_id"""

_FIXTURE_SCHEMA = """
CREATE TABLE shipments (
    shipment_id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    hub_id TEXT NOT NULL,
    cohort_month TEXT NOT NULL,
    promised_at TEXT NOT NULL,
    delivered_at TEXT,
    status TEXT NOT NULL,
    delay_reason TEXT
);
CREATE VIEW delivery_fact AS
SELECT org_id, hub_id, cohort_month, promised_at, delivered_at, delay_reason
FROM shipments
WHERE status = 'delivered' AND delivered_at IS NOT NULL;
"""


@dataclass(frozen=True, slots=True)
class Principal:
    actor: str
    organization: str
    hubs: tuple[Hub, ...]


class DeliveryStoreUnavailable(Exception):
    """The selected reader could not complete a delivery query."""


@dataclass(frozen=True, slots=True)
class Cohort:
    month: str
    hub: Hub
    eligible: int
    on_time: int
    sorting_backlog: int


@dataclass(frozen=True, slots=True)
class DeliveryRows:
    query: str
    cohorts: list[Cohort]


type DeliveryReader = Callable[[Principal, tuple[str, str], tuple[Hub, ...]], DeliveryRows]


def delivery_bindings(
    organization: str, months: tuple[str, str], hubs: tuple[Hub, ...]
) -> dict[str, str | None]:
    if not 1 <= len(hubs) <= 3:
        raise ValueError("Expected one to three authorized hubs")
    bindings: dict[str, str | None] = {
        "organization": organization,
        "before_month": months[0],
        "after_month": months[1],
    }
    bindings.update({f"hub_{index + 1}": hubs[index] if index < len(hubs) else None for index in range(3)})
    return bindings


def delivery_cohorts(
    principal: Principal, months: tuple[str, str], hubs: tuple[Hub, ...]
) -> DeliveryRows:
    bindings = delivery_bindings(principal.organization, months, hubs)
    with closing(sqlite3.connect(":memory:")) as database:
        database.executescript(_FIXTURE_SCHEMA)
        database.executemany(
            "INSERT INTO shipments VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (shipment.database_row() for shipment in shipments()),
        )
        database.commit()
        database.execute("PRAGMA query_only = ON")
        return DeliveryRows(DELIVERY_QUERY, [Cohort(*row) for row in database.execute(DELIVERY_QUERY, bindings)])
