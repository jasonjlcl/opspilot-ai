"""Deterministic request routing, scope checks, and delivery calculations."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from .capacity import CapacityEvidence
from .delivery_store import Cohort, DeliveryReader, DeliveryRows, Principal, delivery_cohorts
from .fixtures import DATASET, DEMO_DATE, HUB_LABELS, HUBS, ORGANIZATION, Hub
from .policy_evidence import PolicyFinding

DEMO_QUESTION = "Why did our on-time delivery rate decrease last month?"

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_MONTH_PHRASE = re.compile(
    r"\b(" + "|".join(_MONTHS) + r")\b(?:\.?\s+(20\d{2})\b)?"
)
_DELIVERY = re.compile(r"\b(?:on[ -]?time|punctuality|delivery|deliveries|shipment performance)\b")


class ScopeDenied(Exception):
    """The request or identity does not have access to the requested data."""


_PRINCIPALS = {
    "analyst": Principal("analyst", ORGANIZATION, HUBS),
    "east-analyst": Principal("east-analyst", ORGANIZATION, ("east",)),
}


@dataclass(frozen=True, slots=True)
class Observation:
    month: str
    eligible: int
    on_time: int
    rate_percent: float | None


@dataclass(frozen=True, slots=True)
class Contribution:
    hub: Hub
    hub_label: str
    additional_late: int
    network_additional_late: int


@dataclass(frozen=True, slots=True)
class Evidence:
    dataset: str
    scope: tuple[Hub, ...]
    query: str
    grouped_rows: list[Cohort]


@dataclass(frozen=True, slots=True)
class Analysis:
    status: Literal["complete", "clarification", "insufficient_evidence"]
    summary: str
    observations: list[Observation]
    change_pp: float | None = None
    contribution: Contribution | None = None
    evidence: Evidence | None = None
    policy: PolicyFinding | None = None
    capacity: CapacityEvidence | None = None


@dataclass(frozen=True, slots=True)
class DeliveryPlan:
    principal: Principal
    months: tuple[str, str]
    scope: tuple[Hub, ...]


type DeliveryStage = Literal[
    "delivery.intent_resolved", "delivery.model_checking", "delivery.model_confirmed",
    "delivery.model_clarification", "delivery.model_fallback", "delivery.query_validated",
    "delivery.query_completed", "delivery.analysis_ready", "policy.lookup_started", "policy.lookup_completed",
    "capacity.query_completed",
]


def previous_month(value: date) -> date:
    return date(value.year - 1, 12, 1) if value.month == 1 else date(value.year, value.month - 1, 1)


def _comparison_period(question: str) -> tuple[str, str] | None:
    if re.search(r"\b(?:last (?:two |2 )?months?|previous (?:two |2 )?months?)\b", question):
        after = previous_month(DEMO_DATE)
        return previous_month(after).strftime("%Y-%m"), after.strftime("%Y-%m")

    periods = requested_months(question)
    if len(periods) == 1:
        periods.insert(0, previous_month(periods[0]))
    if len(periods) != 2:
        return None
    return periods[0].strftime("%Y-%m"), periods[1].strftime("%Y-%m")


def requested_months(question: str) -> list[date]:
    found = [
        (_MONTHS[match[1]], match[2]) for match in _MONTH_PHRASE.finditer(question)
        if match[1] != "may" or match[2]
    ]
    specified_years = {int(year) for _, year in found if year is not None}
    shared_year = next(iter(specified_years)) if len(specified_years) == 1 else None
    return sorted({
        date(
            int(year) if year else shared_year or (DEMO_DATE.year - (month >= DEMO_DATE.month)),
            month,
            1,
        )
        for month, year in found
    })


def _percent(numerator: int, denominator: int) -> Decimal | None:
    return Decimal(numerator) * 100 / denominator if denominator else None


def _rounded(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def delivery_scope(question: str, principal: Principal) -> tuple[Hub, ...]:
    question = " ".join(question.casefold().replace("‑", "-").replace("–", "-").split())
    requested = tuple(hub for hub in HUBS if re.search(rf"\b{hub}\b", question))
    if re.search(r"\b(?:all (?:hubs|sites|regions)|network[ -]wide)\b", question):
        requested = HUBS
    if not set(requested).issubset(principal.hubs):
        raise ScopeDenied
    return requested or principal.hubs


def delivery_principal(actor: str) -> Principal:
    principal = _PRINCIPALS.get(actor)
    if principal is None:
        raise ScopeDenied
    return principal


def recognizes_delivery(question: str) -> bool:
    return bool(_DELIVERY.search(question.casefold().replace("‑", "-").replace("–", "-")))


def plan_delivery(
    question: str, actor: str, *, on_progress: Callable[[DeliveryStage], None] | None = None,
) -> DeliveryPlan | Analysis:
    principal = delivery_principal(actor)
    normalized = " ".join(question.casefold().replace("‑", "-").replace("–", "-").split())
    if not recognizes_delivery(normalized):
        return Analysis(
            "clarification",
            "Which delivery metric and period should I compare? Try asking about last month’s on-time delivery rate.",
            [],
        )
    if on_progress is not None:
        on_progress("delivery.intent_resolved")
    scope = delivery_scope(normalized, principal)
    months = _comparison_period(normalized)
    if months is None:
        return Analysis(
            "clarification",
            "Which months should I compare? Try “November and December 2025” or “last month.”",
            [],
        )
    return DeliveryPlan(principal, months, scope)


def summarize_delivery(plan: DeliveryPlan, result: DeliveryRows) -> Analysis:
    months, scope = plan.months, plan.scope
    rows = result.cohorts
    evidence = Evidence(DATASET, scope, result.query, rows)
    rates: list[Decimal | None] = []
    observations: list[Observation] = []
    for month in months:
        eligible = sum(row.eligible for row in rows if row.month == month)
        on_time = sum(row.on_time for row in rows if row.month == month)
        rate = _percent(on_time, eligible)
        rates.append(rate)
        observations.append(
            Observation(month, eligible, on_time, _rounded(rate) if rate is not None else None)
        )

    before_rate, after_rate = rates
    if before_rate is None or after_rate is None:
        return Analysis(
            "insufficient_evidence",
            "There are no eligible deliveries in at least one of those months for this scope.",
            observations,
            evidence=evidence,
        )

    difference = _rounded(after_rate - before_rate)
    before, after = observations
    before_label = date.fromisoformat(before.month + "-01").strftime("%B %Y")
    after_label = date.fromisoformat(after.month + "-01").strftime("%B %Y")
    summary = (
        f"On-time delivery moved from {before.rate_percent:.1f}% in {before_label} to "
        f"{after.rate_percent:.1f}% in {after_label}, a change of {difference:+.1f} percentage points."
    )
    contribution = None
    additional_late = (after.eligible - after.on_time) - (before.eligible - before.on_time)
    if len(scope) > 1 and additional_late > 0:
        late_by_cohort = {(row.month, row.hub): row.eligible - row.on_time for row in rows}
        differences = {
            hub: late_by_cohort.get((after.month, hub), 0) - late_by_cohort.get((before.month, hub), 0)
            for hub in scope
        }
        largest_hub = max(scope, key=differences.__getitem__)
        contribution = Contribution(largest_hub, HUB_LABELS[largest_hub], differences[largest_hub], additional_late)
        summary += (
            f" {contribution.hub_label} contributed {contribution.additional_late} to the net increase "
            f"of {additional_late} late deliveries. The counts show contribution, with cause still unverified."
        )
    return Analysis("complete", summary, observations, difference, contribution, evidence)


def read_delivery(plan: DeliveryPlan, reader: DeliveryReader | None) -> DeliveryRows:
    return (reader or delivery_cohorts)(plan.principal, plan.months, plan.scope)


def analyze_delivery(
    question: str, actor: str = "analyst", *, reader: DeliveryReader | None = None,
) -> Analysis:
    plan = plan_delivery(question, actor)
    if isinstance(plan, Analysis):
        return plan
    return summarize_delivery(plan, read_delivery(plan, reader))
