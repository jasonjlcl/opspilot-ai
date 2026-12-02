"""Bounded sort-capacity reads for the synthetic warehouse dataset."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date

from .delivery_store import Principal
from .fixtures import DATASET, Hub, capacity_fixture_rows

_QUERY = """SELECT observed_on, hub_id, sort_load, available_capacity
FROM sort_capacity
WHERE organization = :organization
  AND observed_on BETWEEN :start AND :end
  AND hub_id IN (:hub_1, :hub_2, :hub_3)
ORDER BY observed_on, hub_id
LIMIT 32"""


@dataclass(frozen=True, slots=True)
class CapacityPlan:
    principal: Principal
    scope: tuple[Hub, ...]
    start: date
    end: date


@dataclass(frozen=True, slots=True)
class CapacityReading:
    day: str
    hub: Hub
    sort_load: int
    available_capacity: int
    utilization_percent: float


@dataclass(frozen=True, slots=True)
class CapacityEvidence:
    dataset: str
    scope: tuple[Hub, ...]
    query: str
    readings: list[CapacityReading]


def read_capacity(plan: CapacityPlan) -> CapacityEvidence:
    bindings = {"organization": plan.principal.organization, "start": plan.start.isoformat(), "end": plan.end.isoformat()}
    bindings.update({f"hub_{index + 1}": hub for index, hub in enumerate((*plan.scope, None, None)[:3])})
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("""CREATE TABLE sort_capacity (
            organization TEXT NOT NULL,
            observed_on TEXT NOT NULL,
            hub_id TEXT NOT NULL,
            sort_load INTEGER NOT NULL CHECK (sort_load >= 0),
            available_capacity INTEGER NOT NULL CHECK (available_capacity > 0),
            PRIMARY KEY (organization, observed_on, hub_id)
        )""")
        db.executemany("INSERT INTO sort_capacity VALUES (?, ?, ?, ?, ?)", capacity_fixture_rows())
        db.execute("PRAGMA query_only = ON")
        readings = [
            CapacityReading(day, hub, load, available, round(load * 100 / available, 1))
            for day, hub, load, available in db.execute(_QUERY, bindings)
        ]
    return CapacityEvidence(DATASET, plan.scope, _QUERY, readings)
