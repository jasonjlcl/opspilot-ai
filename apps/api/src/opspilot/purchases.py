"""Durable review and execution ledger for synthetic purchases on localhost."""

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from time import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .delivery import ScopeDenied, delivery_principal
from .fixtures import Hub, ORGANIZATION
from .policies import lookup_policy
from .policy_evidence import PolicyCitation
from .run_store import RunStore

type PurchaseStatus = Literal["pending", "approved", "rejected", "expired", "blocked", "applied"]
type ReviewChoice = Literal["approve", "reject"]
type PurchaseStage = Literal["purchase.review_checked", "purchase.simulation_started", "purchase.simulation_completed"]

_MANAGER_HUBS = {"east-manager": ("east",)}
_QUOTE_REQUIRED_CENTS = 200_000
_REVIEW_SECONDS = 24 * 60 * 60
_POLICY_QUESTION = "Show PROC-001 section 3.2"
_POLICY_TEXT = "A purchase of SGD 2,000 or more requires a quote reference and approval from the Operations Manager."
_SCHEMA = """
CREATE TABLE IF NOT EXISTS purchase_proposals (
    id TEXT PRIMARY KEY,
    organization TEXT NOT NULL,
    requester TEXT NOT NULL,
    hub TEXT NOT NULL CHECK (hub IN ('north', 'east', 'west')),
    request_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    policy_json TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL CHECK (expires_at > created_at),
    UNIQUE (organization, requester, request_key)
);
CREATE INDEX IF NOT EXISTS purchase_proposals_scope
    ON purchase_proposals (organization, hub, created_at DESC);

CREATE TABLE IF NOT EXISTS purchase_reviews (
    proposal_id TEXT PRIMARY KEY REFERENCES purchase_proposals(id),
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'blocked', 'applied')),
    reviewer TEXT,
    choice TEXT CHECK (choice IN ('approve', 'reject')),
    reason TEXT,
    decided_at INTEGER
);
CREATE INDEX IF NOT EXISTS purchase_reviews_status ON purchase_reviews (status, proposal_id);

CREATE TABLE IF NOT EXISTS purchase_effects (
    proposal_id TEXT PRIMARY KEY REFERENCES purchase_proposals(id),
    receipt_id TEXT NOT NULL UNIQUE,
    payload_hash TEXT NOT NULL,
    applied_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS purchase_audit (
    proposal_id TEXT NOT NULL REFERENCES purchase_proposals(id),
    event TEXT NOT NULL,
    actor TEXT NOT NULL,
    occurred_at INTEGER NOT NULL,
    PRIMARY KEY (proposal_id, event)
);
"""
_SNAPSHOT = """
SELECT p.*, r.status, r.reviewer, r.choice, r.reason, r.decided_at, e.receipt_id
FROM purchase_proposals p
JOIN purchase_reviews r ON r.proposal_id = p.id
LEFT JOIN purchase_effects e ON e.proposal_id = p.id
"""


class PurchaseConflict(Exception):
    """The proposal or decision does not match its saved state."""


class PurchaseMissing(Exception):
    """The proposal is absent or outside the caller's review scope."""


class QuoteRequired(Exception):
    """The proposal needs a synthetic quote reference."""


class PurchasePolicyUnavailable(Exception):
    """The supported purchase clause is unavailable."""


class PurchaseDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    hub: Hub
    supplier: Literal["Anchor Cartons", "Meridian Packaging"]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    amount_cents: Annotated[int, Field(strict=True, gt=0, le=99_999_999)]
    quote_ref: Annotated[str, StringConstraints(pattern=r"^Q-DEMO-[A-Z0-9-]{1,24}$")] | None = None


class PurchaseDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    revision: Literal[1]
    payload_hash: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    choice: ReviewChoice
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None


class PurchaseEvent(BaseModel):
    event: str
    actor: str
    occurred_at: str


class SimulationApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    proposal_id: UUID
    revision: Literal[1] = 1
    payload_hash: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class SimulationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["applied", "blocked", "expired"]
    receipt_id: str | None


class PurchaseSnapshot(BaseModel):
    proposal_id: str
    revision: Literal[1] = 1
    requester: str
    details: PurchaseDetails
    currency: Literal["SGD"] = "SGD"
    payload_hash: str
    policy: PolicyCitation
    status: PurchaseStatus
    created_at: str
    expires_at: str
    reviewer: str | None
    choice: ReviewChoice | None
    reason: str | None
    decided_at: str | None
    receipt_id: str | None
    activity: list[PurchaseEvent]


def _canonical(data: dict) -> str:
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _payload_hash(
    proposal_id: str, requester: str, payload_json: str, policy_json: str, expires_at: int,
) -> str:
    binding = [proposal_id, ORGANIZATION, requester, 1, "SGD", expires_at, payload_json, policy_json]
    return sha256(json.dumps(binding, separators=(",", ":")).encode()).hexdigest()


def purchase_policy(actor: str) -> PolicyCitation:
    citation = lookup_policy(_POLICY_QUESTION, delivery_principal(actor)).citation
    if citation is None or citation.revision != 1 or citation.excerpt != _POLICY_TEXT:
        raise PurchasePolicyUnavailable
    return citation


def _policy_for(actor: str) -> str:
    return _canonical(asdict(purchase_policy(actor)))


def _validate_details(actor: str, details: PurchaseDetails) -> None:
    if details.hub not in delivery_principal(actor).hubs:
        raise ScopeDenied
    if details.amount_cents >= _QUOTE_REQUIRED_CENTS and details.quote_ref is None:
        raise QuoteRequired


def _validate_reviewer(reviewer: str, requester: str, hub: str) -> None:
    if reviewer == requester or hub not in _MANAGER_HUBS.get(reviewer, ()):
        raise ScopeDenied


def _utc(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def _audit(db: sqlite3.Connection, proposal_id: str, event: str, actor: str, now: int) -> None:
    db.execute("INSERT INTO purchase_audit VALUES (?, ?, ?, ?)", (proposal_id, event, actor, now))


class PurchaseStore:
    def __init__(self, journal: RunStore):
        self.journal = journal

    def initialize(self) -> None:
        with self.journal.connect() as db:
            db.executescript(_SCHEMA)

    @staticmethod
    def _read(db: sqlite3.Connection, proposal_id: str) -> sqlite3.Row:
        row = db.execute(_SNAPSHOT + " WHERE p.id = ? AND p.organization = ?", (proposal_id, ORGANIZATION)).fetchone()
        if row is None:
            raise PurchaseMissing
        return row

    @staticmethod
    def _visible(row: sqlite3.Row, actor: str) -> bool:
        if actor in _MANAGER_HUBS:
            return row["hub"] in _MANAGER_HUBS[actor]
        try:
            return row["requester"] == actor and row["hub"] in delivery_principal(actor).hubs
        except ScopeDenied:
            return False

    @staticmethod
    def _snapshot(db: sqlite3.Connection, row: sqlite3.Row) -> PurchaseSnapshot:
        events = db.execute(
            "SELECT event, actor, occurred_at FROM purchase_audit WHERE proposal_id = ? ORDER BY rowid",
            (row["id"],),
        )
        return PurchaseSnapshot(
            proposal_id=row["id"], requester=row["requester"],
            details=PurchaseDetails.model_validate_json(row["payload_json"]),
            policy=PolicyCitation(**json.loads(row["policy_json"])), payload_hash=row["payload_hash"],
            status=row["status"], created_at=_utc(row["created_at"]), expires_at=_utc(row["expires_at"]),
            reviewer=row["reviewer"], choice=row["choice"], reason=row["reason"],
            decided_at=_utc(row["decided_at"]) if row["decided_at"] is not None else None,
            receipt_id=row["receipt_id"],
            activity=[PurchaseEvent(event=event, actor=actor, occurred_at=_utc(at)) for event, actor, at in events],
        )

    def create(self, actor: str, key: str, details: PurchaseDetails) -> PurchaseSnapshot:
        _validate_details(actor, details)
        payload = _canonical(details.model_dump())
        with self.journal.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                _SNAPSHOT + " WHERE p.organization = ? AND p.requester = ? AND p.request_key = ?",
                (ORGANIZATION, actor, key),
            ).fetchone()
            if existing is not None:
                if existing["payload_json"] != payload:
                    raise PurchaseConflict
                return self._snapshot(db, existing)

            now = int(time())
            expires_at = now + _REVIEW_SECONDS
            proposal_id = str(uuid4())
            policy = _policy_for(actor)
            digest = _payload_hash(proposal_id, actor, payload, policy, expires_at)
            db.execute(
                """INSERT INTO purchase_proposals
                (id, organization, requester, hub, request_key, payload_json, payload_hash, policy_json, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (proposal_id, ORGANIZATION, actor, details.hub, key, payload, digest, policy, now, expires_at),
            )
            db.execute("INSERT INTO purchase_reviews (proposal_id, status) VALUES (?, 'pending')", (proposal_id,))
            _audit(db, proposal_id, "submitted", actor, now)
            return self._snapshot(db, self._read(db, proposal_id))

    def get(self, actor: str, proposal_id: str) -> PurchaseSnapshot:
        with self.journal.connect() as db:
            db.execute("BEGIN")
            row = self._read(db, proposal_id)
            if not self._visible(row, actor):
                raise PurchaseMissing
            return self._snapshot(db, row)

    def recent(self, actor: str) -> list[PurchaseSnapshot]:
        with self.journal.connect() as db:
            db.execute("BEGIN")
            if actor in _MANAGER_HUBS:
                hubs = _MANAGER_HUBS[actor]
                clause = " AND p.hub IN (" + ",".join("?" for _ in hubs) + ")"
                bindings = hubs
            else:
                principal = delivery_principal(actor)
                clause = " AND p.requester = ? AND p.hub IN (" + ",".join("?" for _ in principal.hubs) + ")"
                bindings = (actor, *principal.hubs)
            rows = db.execute(
                _SNAPSHOT + " WHERE p.organization = ?" + clause +
                " ORDER BY r.status IN ('pending', 'approved') DESC, p.created_at DESC, p.rowid DESC LIMIT 30",
                (ORGANIZATION, *bindings),
            ).fetchall()
            return [self._snapshot(db, row) for row in rows]

    def decide(self, actor: str, proposal_id: str, decision: PurchaseDecision) -> PurchaseSnapshot:
        with self.journal.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._read(db, proposal_id)
            if not self._visible(row, actor):
                raise PurchaseMissing
            _validate_reviewer(actor, row["requester"], row["hub"])
            if decision.payload_hash != row["payload_hash"]:
                raise PurchaseConflict
            if row["choice"] == decision.choice and row["reviewer"] == actor and row["reason"] == decision.reason:
                return self._snapshot(db, row)

            now = int(time())
            if row["status"] != "pending" or now >= row["expires_at"]:
                raise PurchaseConflict
            if decision.choice == "approve" and not self._is_current(row):
                raise PurchaseConflict
            status = "approved" if decision.choice == "approve" else "rejected"
            db.execute(
                """UPDATE purchase_reviews SET status = ?, reviewer = ?, choice = ?, reason = ?, decided_at = ?
                WHERE proposal_id = ?""",
                (status, actor, decision.choice, decision.reason, now, proposal_id),
            )
            _audit(db, proposal_id, status, actor, now)
            return self._snapshot(db, self._read(db, proposal_id))

    @staticmethod
    def _is_current(row: sqlite3.Row) -> bool:
        expected = _payload_hash(
            row["id"], row["requester"], row["payload_json"], row["policy_json"], row["expires_at"],
        )
        if expected != row["payload_hash"]:
            return False
        try:
            details = PurchaseDetails.model_validate_json(row["payload_json"])
            _validate_details(row["requester"], details)
            return details.hub == row["hub"] and row["policy_json"] == _policy_for(row["requester"])
        except (ScopeDenied, QuoteRequired, PurchasePolicyUnavailable, ValueError):
            return False

    def ready_review(self) -> str | None:
        """Find one durable decision or overdue review for the graph worker."""
        with self.journal.connect() as db:
            candidate = db.execute(
                """SELECT p.id FROM purchase_proposals p JOIN purchase_reviews r ON r.proposal_id = p.id
                WHERE p.organization = ? AND (r.status = 'approved' OR (r.status = 'pending' AND p.expires_at <= ?))
                ORDER BY p.created_at, p.rowid LIMIT 1""",
                (ORGANIZATION, int(time())),
            ).fetchone()
        return candidate["id"] if candidate is not None else None

    @staticmethod
    def _finish_review(
        db: sqlite3.Connection, proposal_id: str, status: Literal["applied", "blocked", "expired"], now: int,
    ) -> None:
        db.execute("UPDATE purchase_reviews SET status = ? WHERE proposal_id = ?", (status, proposal_id))
        _audit(db, proposal_id, status, "simulator", now)

    def prepare_simulation(self, proposal_id: str) -> SimulationApproval | None:
        """Read the saved review before dispatching the tool."""
        with self.journal.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._read(db, proposal_id)
            if row["status"] not in {"pending", "approved"}:
                return None
            now = int(time())
            if now >= row["expires_at"]:
                self._finish_review(db, proposal_id, "expired", now)
                return None
            if row["status"] == "pending":
                return None
            if not self._has_current_approval(row, now):
                self._finish_review(db, proposal_id, "blocked", now)
                return None
            return SimulationApproval(proposal_id=proposal_id, payload_hash=row["payload_hash"])

    def _has_current_approval(self, row: sqlite3.Row, now: int) -> bool:
        try:
            _validate_reviewer(row["reviewer"], row["requester"], row["hub"])
        except ScopeDenied:
            return False
        return (
            row["choice"] == "approve" and row["decided_at"] is not None
            and row["created_at"] <= row["decided_at"] <= now
            and self._is_current(row)
        )

    def apply_simulation(self, binding: SimulationApproval) -> SimulationResult:
        """Recheck the durable approval and commit the receipt and audit together."""
        proposal_id = str(binding.proposal_id)
        with self.journal.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._read(db, proposal_id)
            if binding.payload_hash != row["payload_hash"]:
                raise PurchaseConflict
            if row["status"] in {"applied", "blocked", "expired"}:
                return SimulationResult(status=row["status"], receipt_id=row["receipt_id"])
            if row["status"] != "approved":
                raise PurchaseConflict
            now = int(time())
            receipt_id = None
            if now >= row["expires_at"]:
                status = "expired"
            elif not self._has_current_approval(row, now):
                status = "blocked"
            else:
                status = "applied"
                receipt_id = "SIM-" + proposal_id
                db.execute(
                    "INSERT INTO purchase_effects VALUES (?, ?, ?, ?)",
                    (proposal_id, receipt_id, row["payload_hash"], now),
                )
            self._finish_review(db, proposal_id, status, now)
            return SimulationResult(status=status, receipt_id=receipt_id)
