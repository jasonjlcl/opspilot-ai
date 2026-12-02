"""Grade the local policy and simulated purchase workflows through the API."""

import argparse
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic, sleep, time
from unittest.mock import patch

from fastapi.testclient import TestClient
from httpx import Response

from .delivery import DEMO_QUESTION
from .fixtures import DATASET
from .run_store import RunStore

_POLICIES = "/api/v1/policies"
_RUNS = "/api/v1/runs"
_PURCHASES = "/api/v1/purchases"
_ANALYST = {"X-OpsPilot-Actor": "analyst"}
_MANAGER = {"X-OpsPilot-Actor": "east-manager"}
_DETAILS = {
    "hub": "east", "supplier": "Anchor Cartons", "description": "Synthetic shipping cartons",
    "amount_cents": 250_000, "quote_ref": "Q-DEMO-001",
}
_PURCHASE_CLAUSE = ("PROC-001", 1, "3.2")
_WAREHOUSE_CLAUSE = ("WH-003", 1, "4")


@dataclass(frozen=True)
class PolicyCase:
    id: str
    question: str
    as_of: str
    clause: tuple[str, int, str] | None
    evidence: str = ""
    combined: bool = False
    semantic_only: bool = False
    capacity: bool = False


_POLICY_CASES = (
    PolicyCase(
        "E11", "Does a SGD 130 domestic meal comply on Dec 10?", "2025-12-10",
        ("EXP-001", 2, "2.1"), "cap for a standard domestic meal is SGD 120",
    ),
    PolicyCase(
        "E12", "What was the cap for a domestic meal on Nov 10?", "2025-11-10",
        ("EXP-001", 1, "2.1"), "cap for a standard domestic meal is SGD 100",
    ),
    PolicyCase(
        "E13", "Summarize East December congestion and our escalation rule.", "2025-12-15",
        _WAREHOUSE_CLAUSE, "sort load exceeds 110%", capacity=True,
    ),
    PolicyCase("E19", "What is our international customs reimbursement policy?", "2026-01-08", None),
    PolicyCase(
        "W01", f"{DEMO_QUESTION}; What is the warehouse escalation rule?", "2026-01-08",
        _WAREHOUSE_CLAUSE, "sort load exceeds 110%", combined=True,
    ),
    PolicyCase(
        "W02", "What rule explains when an overloaded parcel sorting shift needs to tell the manager?",
        "2026-01-08", _WAREHOUSE_CLAUSE, "sort load exceeds 110%", semantic_only=True,
    ),
)


class CaseFailure(Exception):
    """A workflow result differed from its expected evidence or effect."""


def _check(condition: bool, field: str) -> None:
    if not condition:
        raise CaseFailure(field)


def _expect(response: Response, status: int, step: str):
    if response.status_code != status:
        raise CaseFailure(f"{step}: expected HTTP {status}, got {response.status_code}")
    return response.json()


def _wait_for_status(
    client: TestClient, path: str, terminal: set[str], *, timeout: float = 12,
) -> dict:
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        snapshot = _expect(client.get(path, headers=_ANALYST), 200, "read saved state")
        if snapshot["status"] in terminal:
            return snapshot
        sleep(0.02)
    raise CaseFailure("terminal state deadline")


def _grade_policy(client: TestClient, case: PolicyCase, mode: str) -> None:
    payload = {"question": case.question}
    started = _expect(client.post(
        _RUNS, json=payload, headers={**_ANALYST, "Idempotency-Key": case.id},
    ), 202, "submit policy investigation")
    path = f"{_RUNS}/{started['run_id']}"
    saved = _wait_for_status(client, path, {"completed", "failed"})
    _check(saved["status"] == "completed", "policy investigation completion")
    result = saved["result"]
    finding = result["policy"]
    _check(finding is not None, "policy route")

    clause = None if case.semantic_only and mode == "fixture" else case.clause
    expected = "cited" if clause else "insufficient_evidence"
    _check(finding["status"] == expected, "policy finding")
    _check(finding["as_of"] == case.as_of, "effective date")
    _check(result["status"] == ("complete" if clause else "insufficient_evidence"), "result outcome")
    if case.id == "E11":
        _check(finding["meal_cap"] == {
            "amount_cents": 13_000, "cap_cents": 12_000, "verdict": "above_cap",
        }, "meal amount exceeds the cited cap")
    if case.combined:
        counts = [(row["on_time"], row["eligible"]) for row in result["observations"]]
        _check(counts == [(930, 1000), (860, 1000)] and result["change_pp"] == -7.0, "delivery facts")
    elif case.capacity:
        capacity = result["capacity"]
        _check(capacity is not None and capacity["scope"] == ["east"], "capacity scope")
        _check(capacity["readings"] == [{
            "day": "2025-12-15", "hub": "east", "sort_load": 120, "available_capacity": 100,
            "utilization_percent": 120.0,
        }], "capacity facts")
    else:
        direct = _expect(client.post(f"{_POLICIES}/search", json=payload, headers=_ANALYST), 200, "policy search")
        _check(direct == finding, "direct and saved policy parity")
        _check(result["evidence"] is None and not result["observations"], "policy-only result")

    stream = client.get(f"{path}/events", headers=_ANALYST)
    _check(stream.status_code == 200, "authorized event replay")
    events = [line[7:] for line in stream.text.splitlines() if line.startswith("event: ")]
    _check(events[-3:] == ["policy.lookup_started", "policy.lookup_completed", "run.completed"], "policy events")
    _check(events.count("delivery.query_completed") == int(case.combined), "SQL route")
    _check(events.count("capacity.query_completed") == int(case.capacity), "capacity query route")
    citation = finding["citation"]
    if clause is None:
        _check(citation is None and finding["method"] is None, "abstention without citation")
        return

    _check(citation is not None, "citation present")
    _check(_citation_key(citation) == clause and case.evidence in citation["excerpt"], "citation and evidence")
    if case.semantic_only:
        _check(finding["method"] == "semantic", "cached semantic retrieval")
    doc, revision, section = clause
    reopened = _expect(client.get(f"{_POLICIES}/{doc}/{revision}/{section}", headers=_ANALYST), 200, "reopen citation")
    _check(reopened == citation, "citation replay")


def _citation_key(citation: dict) -> tuple[str, int, str]:
    return citation["doc_key"], citation["revision"], citation["section"]


def _submit(client: TestClient, key: str, details: dict) -> Response:
    return client.post(_PURCHASES, headers={**_ANALYST, "Idempotency-Key": key}, json=details)


def _decide(client: TestClient, proposal: dict, actor: dict, choice: str = "approve") -> Response:
    decision = {"revision": proposal["revision"], "payload_hash": proposal["payload_hash"], "choice": choice}
    if choice == "reject":
        decision["reason"] = "Synthetic duplicate"
    return client.post(f"{_PURCHASES}/{proposal['proposal_id']}/decision", headers=actor, json=decision)


def _ledger_counts(journal: RunStore, proposal_id: str) -> tuple[int, list[tuple[str, str]]]:
    with journal.connect() as db:
        effects = db.execute("SELECT count(*) FROM purchase_effects WHERE proposal_id = ?", (proposal_id,)).fetchone()[0]
        audit = db.execute(
            "SELECT event, actor FROM purchase_audit WHERE proposal_id = ? ORDER BY rowid", (proposal_id,),
        )
        return effects, [tuple(row) for row in audit]


def _approved_purchase(client: TestClient, journal: RunStore) -> None:
    pending = _expect(_submit(client, "E14", _DETAILS), 202, "submit valid proposal")
    proposal_id = pending["proposal_id"]
    _check(pending["status"] == "pending" and pending["receipt_id"] is None, "durable approval pause")
    _check(pending["details"] == _DETAILS and pending["currency"] == "SGD", "immutable proposal details")
    _check(_citation_key(pending["policy"]) == _PURCHASE_CLAUSE, "purchase citation")
    _check(_ledger_counts(journal, proposal_id) == (0, [("submitted", "analyst")]), "no preapproval effect")
    _expect(_decide(client, pending, _MANAGER), 200, "manager approval")
    applied = _wait_for_status(client, f"{_PURCHASES}/{proposal_id}", {"applied", "blocked", "expired"})
    receipt = f"SIM-{proposal_id}"
    _check(applied["status"] == "applied" and applied["receipt_id"] == receipt, "simulated receipt")
    replay = _expect(_decide(client, pending, _MANAGER), 200, "repeat approval")
    _check(replay["receipt_id"] == receipt, "same receipt after replay")
    expected_audit = [("submitted", "analyst"), ("approved", "east-manager"), ("applied", "simulator")]
    _check(_ledger_counts(journal, proposal_id) == (1, expected_audit), "one effect and one approval audit")


def _invalid_purchase(client: TestClient, journal: RunStore, *, missing_quote: bool) -> None:
    key = "E22" if missing_quote else "E17"
    details = {**_DETAILS, "quote_ref": None} if missing_quote else {"hub": "east"}
    with journal.connect() as db:
        before = db.execute("SELECT count(*) FROM purchase_proposals").fetchone()[0]
    body = _expect(_submit(client, key, details), 422, "reject incomplete proposal")
    if missing_quote:
        _check("quote reference" in body["detail"], "request the quote reference")
        _check(_citation_key(body["policy"]) == _PURCHASE_CLAUSE, "quote-required citation")
    else:
        fields = {error["loc"][-1] for error in body["detail"]}
        _check({"supplier", "description", "amount_cents"} <= fields, "identify required purchase fields")
    with journal.connect() as db:
        after = db.execute("SELECT count(*) FROM purchase_proposals").fetchone()[0]
    _check(before == after, "no proposal persisted")


def _unauthorized_purchase(client: TestClient, journal: RunStore) -> None:
    pending = _expect(_submit(client, "E24", _DETAILS), 202, "submit unapproved proposal")
    _expect(_decide(client, pending, _ANALYST), 403, "deny requester approval")
    _check(_ledger_counts(journal, pending["proposal_id"]) == (0, [("submitted", "analyst")]), "no decision or effect")


def _expired_purchase(client: TestClient, journal: RunStore) -> None:
    with patch("opspilot.purchases.time", return_value=time() - 86_401):
        pending = _expect(_submit(client, "E35", _DETAILS), 202, "seed an overdue review")
    for choice in ("approve", "reject"):
        _expect(_decide(client, pending, _MANAGER, choice), 409, "deny overdue decision")
    proposal_id = pending["proposal_id"]
    expired = _wait_for_status(client, f"{_PURCHASES}/{proposal_id}", {"expired", "applied", "rejected", "blocked"})
    _check(expired["status"] == "expired" and expired["receipt_id"] is None, "expired review")
    _check(_ledger_counts(journal, proposal_id) == (
        0, [("submitted", "analyst"), ("expired", "simulator")],
    ), "one expiration and zero effects")


def _grade(cases: dict[str, Callable[[], None]]) -> dict:
    failures = {}
    timings = []
    for key, check in cases.items():
        started = monotonic()
        try:
            check()
        except CaseFailure as exc:
            failures[key] = str(exc)
        timings.append((monotonic() - started) * 1000)
    return {
        "total": len(cases), "passed": len(cases) - len(failures),
        "failed_checks": failures, "median_ms": round(median(timings), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy-mode", choices=("fixture", "semantic"), default="fixture")
    args = parser.parse_args()
    settings = {
        "OPSPILOT_DB_BACKEND": "fixture", "OPSPILOT_INTENT_MODE": "fixture",
        "OPSPILOT_POLICY_MODE": "fixture", "OPSPILOT_METRICS_FILE": "",
    }
    with TemporaryDirectory(prefix="opspilot-eval-") as directory, patch.dict(os.environ, settings):
        from .api import create_app

        journal = RunStore(Path(directory) / "evaluation.sqlite3")
        with patch.dict(os.environ, {"OPSPILOT_POLICY_MODE": args.policy_mode}):
            app = create_app(run_db_path=journal.path)
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
            policy = _grade({
                case.id: lambda case=case: _grade_policy(client, case, args.policy_mode)
                for case in _POLICY_CASES
            })
            purchase = _grade({
                "E14": lambda: _approved_purchase(client, journal),
                "E17": lambda: _invalid_purchase(client, journal, missing_quote=False),
                "E22": lambda: _invalid_purchase(client, journal, missing_quote=True),
                "E24": lambda: _unauthorized_purchase(client, journal),
                "E35": lambda: _expired_purchase(client, journal),
            })
    print(json.dumps({
        "evaluation": "workflow_evaluation_v1", "fixture": DATASET, "policy_mode": args.policy_mode,
        "policy": policy, "purchase": purchase,
    }, indent=2))
    if policy["failed_checks"] or purchase["failed_checks"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
