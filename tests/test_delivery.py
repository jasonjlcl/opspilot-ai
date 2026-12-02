from collections import defaultdict

import pytest

from opspilot.delivery import DEMO_QUESTION, ScopeDenied, analyze_delivery
from opspilot.fixtures import BUSINESS_TIMEZONE, ORGANIZATION, shipments


def test_golden_kpi_agrees_with_an_independent_shipment_count():
    counts = defaultdict(lambda: {"eligible": 0, "on_time": 0})
    for shipment in shipments():
        if (
            shipment.organization != ORGANIZATION
            or shipment.status != "delivered"
            or shipment.delivered_at is None
        ):
            continue
        month = shipment.promised_at.astimezone(BUSINESS_TIMEZONE).strftime("%Y-%m")
        counts[month]["eligible"] += 1
        counts[month]["on_time"] += shipment.delivered_at <= shipment.promised_at

    result = analyze_delivery(DEMO_QUESTION)

    assert result.status == "complete"
    assert [(row.month, row.on_time, row.eligible, row.rate_percent) for row in result.observations] == [
        ("2025-11", 930, 1000, 93.0),
        ("2025-12", 860, 1000, 86.0),
    ]
    assert result.change_pp == -7.0
    assert result.contribution is not None
    assert (result.contribution.hub, result.contribution.additional_late, result.contribution.network_additional_late) == (
        "east", 60, 70,
    )
    assert result.evidence is not None
    assert len(result.evidence.grouped_rows) == 6
    assert "cause still unverified" in result.summary
    for row in result.observations:
        assert (row.on_time, row.eligible) == (counts[row.month]["on_time"], counts[row.month]["eligible"])


def test_scope_is_enforced_in_each_query_row():
    result = analyze_delivery("Compare November and December punctuality.", actor="east-analyst")

    assert result.status == "complete"
    assert [(row.on_time, row.eligible, row.rate_percent) for row in result.observations] == [
        (372, 400, 93.0),
        (312, 400, 78.0),
    ]
    assert result.contribution is None
    assert result.evidence is not None
    assert result.evidence.scope == ("east",)
    assert {row.hub for row in result.evidence.grouped_rows} == {"east"}
    assert [row.sorting_backlog for row in result.evidence.grouped_rows] == [8, 60]


@pytest.mark.parametrize("question", [
    "Compare North Hub on-time deliveries in November and December.",
    "Compare last month’s on-time delivery across all hubs.",
])
def test_rejects_unassigned_hubs(question):
    with pytest.raises(ScopeDenied):
        analyze_delivery(question, actor="east-analyst")


@pytest.mark.parametrize("question", ["Why did it drop?", "Compare delivery performance."])
def test_ambiguous_question_returns_no_query(monkeypatch, question):
    def unexpected_query(*args):
        pytest.fail("An unclear request must not reach the SQL adapter")

    monkeypatch.setattr("opspilot.delivery.delivery_cohorts", unexpected_query)
    result = analyze_delivery(question)
    assert result.status == "clarification"
    assert result.evidence is None


def test_zero_denominator_is_not_reported_as_a_zero_percent_rate():
    result = analyze_delivery("Compare on-time delivery for January 2026.", actor="analyst")
    january = result.observations[-1]
    assert result.status == "insufficient_evidence"
    assert (january.month, january.eligible, january.rate_percent) == ("2026-01", 0, None)
    assert result.change_pp is None


def test_exact_deadline_and_local_month_boundary():
    first = next(shipment for shipment in shipments() if shipment.shipment_id == "2025-11-east-0000")
    assert first.delivered_at == first.promised_at
    assert first.database_row()[3] == "2025-11"
    assert first.database_row()[4].startswith("2025-10-31")
