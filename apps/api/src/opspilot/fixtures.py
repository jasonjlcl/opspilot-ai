"""Reproducible row-level synthetic shipments for the initial KPI."""

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from importlib.resources import files
from random import Random
from typing import Iterator, Literal
from zoneinfo import ZoneInfo

Hub = Literal["north", "east", "west"]
HUBS: tuple[Hub, ...] = ("north", "east", "west")
HUB_LABELS: dict[Hub, str] = {
    "north": "North Hub",
    "east": "East Hub",
    "west": "West Hub",
}

_manifest = json.loads(
    files("opspilot").joinpath("data", "harbor-finch-v1.json").read_text(encoding="utf-8")
)
DATASET = _manifest["version"]
ORGANIZATION = _manifest["organization"]
DEMO_DATE = date.fromisoformat(_manifest["as_of"])
BUSINESS_TIMEZONE = ZoneInfo(_manifest["timezone"])


@dataclass(frozen=True, slots=True)
class Shipment:
    shipment_id: str
    organization: str
    hub: Hub
    promised_at: datetime
    delivered_at: datetime | None
    status: str
    delay_reason: str | None = None

    def database_row(self) -> tuple:
        return (
            self.shipment_id,
            self.organization,
            self.hub,
            self.promised_at.astimezone(BUSINESS_TIMEZONE).strftime("%Y-%m"),
            self.promised_at.astimezone(timezone.utc).isoformat(timespec="seconds"),
            self.delivered_at.astimezone(timezone.utc).isoformat(timespec="seconds")
            if self.delivered_at is not None else None,
            self.status,
            self.delay_reason,
        )


def _generate() -> Iterator[Shipment]:
    rng = Random(_manifest["seed"])
    for month, cohorts in _manifest["eligible_cohorts"].items():
        year, month_number = map(int, month.split("-"))
        for hub in HUBS:
            cohort = cohorts[hub]
            on_time, eligible = cohort["on_time"], cohort["eligible"]
            if not 0 <= cohort["sorting_backlog"] <= eligible - on_time <= eligible:
                raise ValueError(f"Invalid fixture cohort for {month} / {hub}")
            for index in range(eligible):
                if index == 0:
                    # Local midnight crosses the previous UTC calendar month.
                    promised = datetime(year, month_number, 1, tzinfo=BUSINESS_TIMEZONE)
                else:
                    promised = datetime(
                        year, month_number, rng.randint(1, 28), 17, tzinfo=BUSINESS_TIMEZONE
                    )
                minutes_late = 0 if index == 0 and on_time else rng.randint(1, 240)
                if index < on_time:
                    minutes_late = -minutes_late
                reason = None
                if index >= on_time:
                    reason = (
                        "sorting_backlog"
                        if index - on_time < cohort["sorting_backlog"]
                        else "other_delay"
                    )
                yield Shipment(
                    f"{month}-{hub}-{index:04}", ORGANIZATION, hub, promised,
                    promised + timedelta(minutes=minutes_late), "delivered", reason,
                )

    boundary = datetime(2025, 12, 24, 17, tzinfo=BUSINESS_TIMEZONE)
    yield Shipment("edge-open", ORGANIZATION, "east", boundary, None, "in_transit")
    yield Shipment("edge-cancelled", ORGANIZATION, "east", boundary, None, "cancelled")
    yield Shipment("edge-unconfirmed", ORGANIZATION, "east", boundary, None, "delivered")
    yield Shipment(
        "edge-unrelated-org", "decoy-logistics", "east", boundary,
        boundary + timedelta(hours=3), "delivered", "sorting_backlog",
    )


@lru_cache(maxsize=1)
def shipments() -> tuple[Shipment, ...]:
    return tuple(_generate())


def capacity_fixture_rows() -> tuple[tuple[str, str, Hub, int, int], ...]:
    return tuple(
        (ORGANIZATION, row["date"], row["hub"], row["sort_load"], row["available_capacity"])
        for row in _manifest["sort_capacity"]
    )
