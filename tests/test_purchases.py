import asyncio
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from stat import S_IMODE
from time import time

import pytest
from httpx import ASGITransport, AsyncClient

from opspilot.api import create_app
from opspilot import purchases
from opspilot.delivery_graph import resume_purchase_graph
from opspilot.purchase_tool import PurchaseToolUnavailable, apply_purchase_tool
from opspilot.purchases import PurchaseConflict, PurchaseDecision, PurchaseDetails, PurchaseStore, SimulationApproval
from opspilot.run_store import RunStore

URL = "/api/v1/purchases"
EAST = {"X-OpsPilot-Actor": "east-analyst"}
MANAGER = {"X-OpsPilot-Actor": "east-manager"}
DETAILS = {
    "hub": "east",
    "supplier": "Anchor Cartons",
    "description": "Synthetic shipping cartons",
    "amount_cents": 250_000,
    "quote_ref": "Q-DEMO-001",
}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def purchase_client(tmp_path, anyio_backend):
    path = tmp_path / "journal.sqlite3"
    app = create_app(run_db_path=path)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            yield client, RunStore(path)


def decision_for(proposal, choice="approve", **extra):
    return {"revision": 1, "payload_hash": proposal["payload_hash"], "choice": choice, **extra}


async def submit(client, key, details=DETAILS, actor=EAST):
    return await client.post(URL, json=details, headers={**actor, "Idempotency-Key": key})


async def wait_for_applied(client, path):
    async with asyncio.timeout(5):
        while True:
            snapshot = (await client.get(path, headers=EAST)).json()
            if snapshot["status"] == "applied":
                return snapshot
            await asyncio.sleep(0.025)


@pytest.mark.anyio
async def test_manager_review_applies_one_effect_and_replays_the_receipt(purchase_client):
    client, journal = purchase_client
    first, replay = await asyncio.gather(submit(client, "same-request"), submit(client, "same-request"))
    assert first.status_code == replay.status_code == 202
    proposal = first.json()
    assert proposal == replay.json()
    assert proposal["status"] == "pending" and proposal["receipt_id"] is None
    assert proposal["policy"]["doc_key"] == "PROC-001"
    assert (await submit(client, "same-request", {**DETAILS, "amount_cents": 260_000})).status_code == 409
    path = URL + "/" + proposal["proposal_id"]
    review = path + "/decision"
    assert (await client.post(review, json=decision_for(proposal), headers=EAST)).status_code == 403
    assert (await client.post(
        review, json={**decision_for(proposal), "payload_hash": "0" * 64}, headers=MANAGER,
    )).status_code == 409
    assert (await client.get(path, headers=MANAGER)).json()["receipt_id"] is None

    reviews = await asyncio.gather(*(
        client.post(review, json=decision_for(proposal), headers=MANAGER) for _ in range(4)
    ))
    assert all(response.status_code == 200 for response in reviews)
    snapshot = await wait_for_applied(client, path)
    assert snapshot["receipt_id"] == "SIM-" + proposal["proposal_id"]
    assert [row["event"] for row in snapshot["activity"]] == ["submitted", "approved", "applied"]
    replayed = await client.post(review, json=decision_for(proposal), headers=MANAGER)
    assert replayed.json() == snapshot
    conflict = await client.post(review, json=decision_for(proposal, "reject", reason="Changed mind"), headers=MANAGER)
    assert conflict.status_code == 409
    with journal.connect() as db:
        assert db.execute("SELECT count(*) FROM purchase_effects").fetchone()[0] == 1


def test_effect_rolls_back_if_audit_fails_and_concurrent_recovery_applies_once(tmp_path, monkeypatch):
    journal = RunStore(tmp_path / "journal.sqlite3")
    journal.initialize()
    store = PurchaseStore(journal)
    store.initialize()
    item = store.create("east-analyst", "rollback", PurchaseDetails(**DETAILS))
    store.decide(
        "east-manager", item.proposal_id,
        PurchaseDecision(revision=1, payload_hash=item.payload_hash, choice="approve"),
    )
    binding = store.prepare_simulation(item.proposal_id)
    assert binding is not None

    def fail_on_effect(db, proposal_id, event, actor, now):
        assert event == "applied"
        raise sqlite3.OperationalError("simulated audit write failure")

    with monkeypatch.context() as fault:
        fault.setattr(purchases, "_audit", fail_on_effect)
        with pytest.raises(sqlite3.OperationalError, match="simulated audit"):
            store.apply_simulation(binding)
    still_approved = store.get("east-analyst", item.proposal_id)
    assert still_approved.status == "approved"
    assert still_approved.receipt_id is None

    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = list(pool.map(lambda _: PurchaseStore(journal).apply_simulation(binding), range(2)))
    snapshot = store.get("east-analyst", item.proposal_id)
    assert snapshot.status == "applied"
    assert snapshot.receipt_id == "SIM-" + item.proposal_id
    assert receipts[0] == receipts[1]
    with journal.connect() as db:
        assert db.execute("SELECT count(*) FROM purchase_effects").fetchone()[0] == 1


@pytest.mark.anyio
@pytest.mark.parametrize("sink_available", [True, False])
async def test_purchase_worker_metrics_are_private_and_do_not_hold_up_the_receipt(
    tmp_path, anyio_backend, monkeypatch, caplog, sink_available,
):
    metrics = tmp_path / "timings.jsonl"
    if not sink_available:
        metrics.mkdir()
    monkeypatch.setenv("OPSPILOT_METRICS_FILE", str(metrics))
    app = create_app(run_db_path=tmp_path / "journal.sqlite3")
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            proposal = (await submit(client, "purchase-metrics")).json()
            path = f"{URL}/{proposal['proposal_id']}"
            review = await client.post(path + "/decision", json=decision_for(proposal), headers=MANAGER)
            assert review.status_code == 200
            applied = await wait_for_applied(client, path)
    assert applied["receipt_id"] == "SIM-" + proposal["proposal_id"]
    if not sink_available:
        assert list(metrics.iterdir()) == []
        assert caplog.messages == ["Local workflow metrics unavailable"]
        return

    raw = metrics.read_text()
    assert DETAILS["description"] not in raw
    assert DETAILS["quote_ref"] not in raw
    assert proposal["payload_hash"] not in raw
    assert S_IMODE(metrics.stat().st_mode) == 0o600
    record = json.loads(raw)
    assert set(record) == {"version", "recorded_at", "workflow", "proposal_id", "outcome", "elapsed_ms", "stages"}
    assert record["version"] == 1 and record["workflow"] == "purchase_review"
    assert record["proposal_id"] == proposal["proposal_id"] and record["outcome"] == "applied"
    assert [stage["event"] for stage in record["stages"]] == [
        "purchase.review_checked", "purchase.simulation_started", "purchase.simulation_completed",
    ]
    offsets = [0, *(stage["offset_ms"] for stage in record["stages"]), record["elapsed_ms"]]
    assert offsets == sorted(offsets)


@pytest.mark.anyio
async def test_purchase_quote_access_and_rejection(purchase_client):
    client, journal = purchase_client
    missing_quote = await submit(client, "no-quote", {**DETAILS, "quote_ref": None})
    assert missing_quote.status_code == 422
    policy = missing_quote.json()["policy"]
    assert (policy["doc_key"], policy["revision"], policy["section"]) == ("PROC-001", 1, "3.2")
    assert (await submit(client, "wrong-hub", {**DETAILS, "hub": "north"})).status_code == 403
    analyst = {"X-OpsPilot-Actor": "analyst"}
    north = (await submit(client, "north", {**DETAILS, "hub": "north"}, analyst)).json()
    north_path = URL + "/" + north["proposal_id"]
    assert (await client.get(north_path, headers=MANAGER)).status_code == 404
    assert (await client.post(north_path + "/decision", json=decision_for(north), headers=MANAGER)).status_code == 404

    below = (await submit(client, "below-limit", {**DETAILS, "amount_cents": 199_999, "quote_ref": None})).json()
    assert below["status"] == "pending"
    assert below["receipt_id"] is None
    path = URL + "/" + below["proposal_id"]
    assert (await client.get(path, headers=analyst)).status_code == 404
    assert [proposal["proposal_id"] for proposal in (await client.get(URL, headers=MANAGER)).json()] == [
        below["proposal_id"],
    ]
    assert (await client.post(path + "/decision", json=decision_for(below, "reject"), headers=MANAGER)).status_code == 422
    rejected = await client.post(
        path + "/decision", json=decision_for(below, "reject", reason="Duplicate request"), headers=MANAGER,
    )
    assert rejected.json()["reason"] == "Duplicate request"
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["receipt_id"] is None
    with journal.connect() as db:
        assert db.execute("SELECT count(*) FROM purchase_effects").fetchone()[0] == 0


def test_pending_approval_survives_restart_but_expired_or_changed_policy_has_no_effect(tmp_path, monkeypatch):
    file = tmp_path / "journal.sqlite3"
    journal = RunStore(file)
    journal.initialize()
    store = PurchaseStore(journal)
    store.initialize()
    details = PurchaseDetails(**DETAILS)
    now = int(time()) - 86_400
    monkeypatch.setattr("opspilot.purchases.time", lambda: now)

    def create(key):
        return store.create("east-analyst", key, details)

    def approve(proposal):
        return store.decide(
            "east-manager", proposal.proposal_id,
            PurchaseDecision(revision=1, payload_hash=proposal.payload_hash, choice="approve"),
        )

    expired = create("expire")
    now += 86_400
    with pytest.raises(PurchaseConflict):
        approve(expired)
    assert store.ready_review() == expired.proposal_id
    assert resume_purchase_graph(store, expired.proposal_id) is None
    assert store.get("east-analyst", expired.proposal_id).status == "expired"

    remembered = create("remembered")
    assert approve(remembered).status == "approved"
    restarted = PurchaseStore(RunStore(file))
    assert restarted.ready_review() == remembered.proposal_id
    receipt = resume_purchase_graph(restarted, remembered.proposal_id)
    assert receipt is not None and receipt.status == "applied"
    assert restarted.ready_review() is None
    assert restarted.get("east-analyst", remembered.proposal_id).status == "applied"

    changed = create("changed")
    assert approve(changed).status == "approved"
    monkeypatch.setattr("opspilot.purchases._policy_for", lambda actor: "changed policy")
    assert resume_purchase_graph(restarted, changed.proposal_id) is None
    blocked = restarted.get("east-analyst", changed.proposal_id)
    assert blocked.status == "blocked" and blocked.receipt_id is None
    with journal.connect() as db:
        assert db.execute("SELECT count(*) FROM purchase_effects").fetchone()[0] == 1


def test_tool_rechecks_a_review_that_changes_after_the_graph_gate(tmp_path):
    journal = RunStore(tmp_path / "journal.sqlite3")
    journal.initialize()
    store = PurchaseStore(journal)
    store.initialize()
    proposal = store.create("east-analyst", "changed-reviewer", PurchaseDetails(**DETAILS))
    store.decide(
        "east-manager", proposal.proposal_id,
        PurchaseDecision(revision=1, payload_hash=proposal.payload_hash, choice="approve"),
    )
    binding = store.prepare_simulation(proposal.proposal_id)
    assert binding is not None
    with journal.connect() as db:
        db.execute("UPDATE purchase_reviews SET reviewer = ? WHERE proposal_id = ?", ("analyst", proposal.proposal_id))
    result = apply_purchase_tool(journal.path, binding)
    assert result.status == "blocked"
    assert result.receipt_id is None
    snapshot = store.get("east-analyst", proposal.proposal_id)
    assert [item.event for item in snapshot.activity] == ["submitted", "approved", "blocked"]
    with journal.connect() as db:
        assert db.execute("SELECT count(*) FROM purchase_effects").fetchone()[0] == 0


def test_tool_requires_a_matching_saved_approval_and_replays_after_lost_ack(tmp_path):
    journal = RunStore(tmp_path / "journal.sqlite3")
    journal.initialize()
    store = PurchaseStore(journal)
    store.initialize()
    proposal = store.create("east-analyst", "mcp-replay", PurchaseDetails(**DETAILS))
    binding = SimulationApproval(proposal_id=proposal.proposal_id, payload_hash=proposal.payload_hash)
    with pytest.raises(PurchaseToolUnavailable):
        apply_purchase_tool(journal.path, binding)
    assert store.get("east-analyst", proposal.proposal_id).receipt_id is None

    store.decide(
        "east-manager", proposal.proposal_id,
        PurchaseDecision(revision=1, payload_hash=proposal.payload_hash, choice="approve"),
    )
    with pytest.raises(PurchaseToolUnavailable):
        apply_purchase_tool(journal.path, binding.model_copy(update={"payload_hash": "0" * 64}))
    assert store.get("east-analyst", proposal.proposal_id).receipt_id is None

    def apply_then_lose_reply(path, saved_approval):
        apply_purchase_tool(path, saved_approval)
        raise PurchaseToolUnavailable

    with pytest.raises(PurchaseToolUnavailable):
        resume_purchase_graph(store, proposal.proposal_id, simulate=apply_then_lose_reply)
    restarted = PurchaseStore(RunStore(journal.path))
    assert restarted.ready_review() is None
    recovered = restarted.get("east-analyst", proposal.proposal_id)
    replayed = apply_purchase_tool(journal.path, binding)
    assert replayed.receipt_id == recovered.receipt_id == "SIM-" + proposal.proposal_id
    assert [item.event for item in recovered.activity] == ["submitted", "approved", "applied"]
    with journal.connect() as db:
        assert db.execute("SELECT count(*) FROM purchase_effects").fetchone()[0] == 1
