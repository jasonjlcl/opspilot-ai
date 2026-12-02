import asyncio
import os
from importlib.resources import files

import pytest
from httpx import ASGITransport, AsyncClient

from opspilot.api import create_app
from opspilot.delivery import DEMO_QUESTION
from opspilot.delivery_store import Principal
from opspilot.policies import citation_key, lookup_policy, ranked_policy_candidates


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def policy_client(tmp_path, anyio_backend):
    app = create_app(run_db_path=tmp_path / "runs.sqlite3")
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            yield client


@pytest.mark.anyio
async def test_policy_lookup_respects_version_boundary_and_exact_source_span(policy_client):
    for as_of, revision, amount in (("2025-11-30", 1, "100"), ("2025-12-01", 2, "120")):
        response = await policy_client.post(
            "/api/v1/policies/search", json={"question": "What is the domestic meal cap?", "as_of": as_of},
        )
        assert response.status_code == 200
        finding = response.json()
        assert finding["status"] == "cited"
        citation = finding["citation"]
        assert (citation["doc_key"], citation["revision"], citation["section"]) == ("EXP-001", revision, "2.1")
        assert f"SGD {amount}" in citation["excerpt"]
        filename = f"exp-001-v{revision}.md"
        source = files("opspilot").joinpath("data", "policies", filename).read_text(encoding="utf-8")
        assert source[citation["start"]:citation["end"]] == citation["excerpt"]
        assert (await policy_client.get(f"/api/v1/policies/EXP-001/{revision}/2.1")).json() == citation

    historical = await policy_client.post(
        "/api/v1/policies/search", json={"question": "What was the cap for a domestic meal on Nov 10?"},
    )
    assert historical.json()["as_of"] == "2025-11-10"
    assert historical.json()["citation"]["revision"] == 1


@pytest.mark.anyio
async def test_meal_cap_comparison_uses_historical_cents_and_avoids_ambiguous_amounts(policy_client):
    for amount, expected in (("100.00", "within_cap"), ("100.01", "above_cap")):
        question = f"Does a SGD {amount} domestic meal comply on Nov 10, 2025?"
        response = await policy_client.post("/api/v1/policies/search", json={"question": question})
        assert response.status_code == 200
        finding = response.json()
        assert finding["citation"]["revision"] == 1
        assert finding["meal_cap"]["cap_cents"] == 10_000 and finding["meal_cap"]["verdict"] == expected

    ambiguous = "Does a SGD 100 domestic meal or one costing SGD 1,000 comply on Nov 10, 2025?"
    response = await policy_client.post("/api/v1/policies/search", json={"question": ambiguous})
    assert response.status_code == 200 and response.json()["meal_cap"] is None


@pytest.mark.anyio
async def test_policy_lookup_abstains_and_citation_conceals_unauthorized_revisions(policy_client):
    east = {"X-OpsPilot-Actor": "east-analyst"}
    for question in (
        "What is the international customs reimbursement policy?",
        "What is the international customer complaint policy?",
        "What is the supplier performance review threshold?",
        "What is the system operations note?",
        "What is the domestic meal cap as of 2025-13-01?",
        "What is the domestic meal cap as of 2025?",
        "What is the domestic meal cap and purchase approval rule?",
    ):
        response = await policy_client.post("/api/v1/policies/search", json={"question": question}, headers=east)
        assert response.json()["status"] == "insufficient_evidence"
        assert response.json()["citation"] is None
        assert "CEDAR-7" not in response.text
    analyst = await policy_client.get("/api/v1/policies/SUP-002/1/3")
    denied = await policy_client.get("/api/v1/policies/SUP-002/1/3", headers=east)
    absent = await policy_client.get("/api/v1/policies/SUP-002/1/99", headers=east)
    assert analyst.status_code == 200
    assert denied.status_code == absent.status_code == 404
    assert denied.json() == absent.json()
    assert lookup_policy("domestic meal", Principal("analyst", "other-org", ("east",))).citation is None

    outside_scope = {"question": "What is the North Hub escalation rule?"}
    assert (await policy_client.post("/api/v1/policies/search", json=outside_scope, headers=east)).status_code == 403

    mixed = {"question": f"{DEMO_QUESTION}; {outside_scope['question']}"}
    created = await policy_client.post("/api/v1/runs", json=mixed, headers={**east, "Idempotency-Key": "denied"})
    path = "/api/v1/runs/" + created.json()["run_id"]
    async with asyncio.timeout(5):
        events = (await policy_client.get(path + "/events", headers=east)).text
    assert "run.failed" in events
    assert "query_completed" not in events and "policy.lookup_completed" not in events


@pytest.mark.anyio
@pytest.mark.parametrize("combined", [False, True])
async def test_saved_policy_run_has_expected_query_and_reauthorizes_saved_citation(
    policy_client, monkeypatch, combined,
):
    question = "What is the warehouse escalation rule?"
    if combined:
        question = f"{DEMO_QUESTION}; {question}"
    request = {"question": question}
    headers = {"Idempotency-Key": "policy-demo"}
    created = await policy_client.post("/api/v1/runs", json=request, headers=headers)
    path = "/api/v1/runs/" + created.json()["run_id"]
    async with asyncio.timeout(5):
        events = await policy_client.get(path + "/events")
    assert "event: policy.lookup_completed" in events.text
    assert ("event: delivery.query_completed" in events.text) is combined
    result = (await policy_client.get(path)).json()["result"]
    assert result["change_pp"] == (-7.0 if combined else None)
    assert result["policy"]["citation"]["doc_key"] == "WH-003"
    assert "110%" in result["policy"]["citation"]["excerpt"]
    monkeypatch.setattr("opspilot.api.resolve_citation", lambda *_: None)
    for response in (
        await policy_client.get(path),
        await policy_client.post("/api/v1/runs", json=request, headers=headers),
    ):
        visible = response.json()["result"]
        assert visible["policy"]["citation"] is None
        assert "same shift" not in response.text
        assert visible["change_pp"] == (-7.0 if combined else None)


@pytest.mark.anyio
async def test_semantic_lookup_in_saved_run_embeds_only_authorized_effective_clauses(tmp_path, monkeypatch):
    passages = []
    queries = []
    question = "What rule applies when I dine on a domestic work trip?"

    class TestEmbeddings:
        def __init__(self, _path):
            pass

        def query(self, text):
            queries.append(text)
            return (1.0, 0.0)

        def passage(self, text):
            passages.append(text)
            return (1.0, 0.0) if "SGD 120" in text else (0.0, 1.0)

    monkeypatch.setenv("OPSPILOT_POLICY_MODE", "semantic")
    monkeypatch.setattr("opspilot.policy_embeddings.PolicyEmbedder", TestEmbeddings)
    app = create_app(run_db_path=tmp_path / "semantic.sqlite3")
    east = {"X-OpsPilot-Actor": "east-analyst"}
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            response = await client.post("/api/v1/policies/search", json={"question": question}, headers=east)
            finding = response.json()
            assert finding["method"] == "semantic"
            assert finding["citation"]["revision"] == 2
            created = await client.post(
                "/api/v1/runs", json={"question": question}, headers={**east, "Idempotency-Key": "semantic-east"},
            )
            path = "/api/v1/runs/" + created.json()["run_id"]
            async with asyncio.timeout(5):
                events = await client.get(path + "/events", headers=east)
            assert "event: policy.lookup_completed" in events.text
            assert (await client.get(path, headers=east)).json()["result"]["policy"] == finding
    assert queries == [question, question]
    assert "Domestic mileage reimbursement." in " ".join(passages)
    assert all(
        not any(term in text for term in ("SGD 100", "Supplier", "CEDAR-7", "three units", "Customer operations export"))
        for text in passages
    )


@pytest.mark.anyio
async def test_section_lookup_returns_a_single_span_and_keeps_historical_grants(policy_client):
    search = "/api/v1/policies/search"
    east = {"X-OpsPilot-Actor": "east-analyst"}
    question = {"question": "Show INV-001 section 2.1"}
    for at, revision, limit in (("2025-12-14", 1, "three"), ("2025-12-15", 2, "two")):
        reply = await policy_client.post(search, json={**question, "as_of": at}, headers=east)
        citation = reply.json()["citation"]
        assert (citation["doc_key"], citation["revision"], citation["section"]) == ("INV-001", revision, "2.1")
        assert f"{limit} units" in citation["excerpt"]
        assert "register" not in citation["excerpt"]
        source = files("opspilot").joinpath("data", "policies", f"inv-001-v{revision}.md").read_text(encoding="utf-8")
        assert source[citation["start"]:citation["end"]] == citation["excerpt"]

    other = (await policy_client.get("/api/v1/policies/INV-001/2/2.2", headers=east)).json()
    assert "reviewer's confirmation" in other["excerpt"]
    assert (await policy_client.get("/api/v1/policies/SEC-001/1/1", headers=east)).status_code == 404
    for ambiguous in ("Show INV-001", "Show INV-001 section 2.1 and section 2.2", "Show INV-001 section 99"):
        result = (await policy_client.post(search, json={"question": ambiguous}, headers=east)).json()
        assert result["citation"] is None

    run = await policy_client.post("/api/v1/runs", json=question, headers={**east, "Idempotency-Key": "exact-clause"})
    target = "/api/v1/runs/" + run.json()["run_id"]
    async with asyncio.timeout(5):
        events = (await policy_client.get(target + "/events", headers=east)).text
    assert "policy.lookup_completed" in events and "delivery.query_completed" not in events
    saved = (await policy_client.get(target, headers=east)).json()["result"]["policy"]["citation"]
    assert (saved["doc_key"], saved["revision"], saved["section"]) == ("INV-001", 2, "2.1")


@pytest.mark.anyio
async def test_section_topics_resolve_procedure_without_citing_neighbor(policy_client):
    search = "/api/v1/policies/search"
    east = {"X-OpsPilot-Actor": "east-analyst"}
    inventory = "What should I write in the stock log after a recount?"
    historical = await policy_client.post(search, json={"question": inventory, "as_of": "2025-12-12"}, headers=east)
    finding = historical.json()
    citation = finding["citation"]
    assert finding["method"] == "phrase"
    assert (citation["doc_key"], citation["revision"], citation["section"]) == ("INV-001", 1, "2.2")
    assert "first count" in citation["excerpt"]

    missing_parcel = "What evidence should the team collect if a package has gone missing?"
    created = await policy_client.post(
        "/api/v1/runs", json={"question": missing_parcel}, headers={**east, "Idempotency-Key": "parcel-evidence"},
    )
    target = "/api/v1/runs/" + created.json()["run_id"]
    async with asyncio.timeout(5):
        events = (await policy_client.get(target + "/events", headers=east)).text
    assert "policy.lookup_completed" in events
    assert "delivery.query_completed" not in events
    finding = (await policy_client.get(target, headers=east)).json()["result"]["policy"]
    assert (finding["citation"]["doc_key"], finding["citation"]["section"]) == ("CS-003", "1")
    assert "last confirmed scan" in finding["citation"]["excerpt"]

    ambiguous = "What evidence and follow-up update does a missing package require?"
    response = await policy_client.post(search, json={"question": ambiguous}, headers=east)
    assert response.json()["citation"] is None


def test_vector_result_cannot_cite_an_out_of_scope_revision():
    class QueryOnly:
        def query(self, _text):
            return (1.0,)

        def passage(self, _text):
            pytest.fail("The database owns passage ranking in pgvector mode")

    east = Principal("east-analyst", "harbor-finch", ("east",))
    question = "What rule applies when I dine on a domestic work trip?"
    for key in (("EXP-001", 1, "2.1"), ("SUP-002", 1, "3"), ("ADMIN-001", 1, "1")):
        def restricted_rank(principal, as_of, query):
            assert principal == east
            assert query == (1.0,)
            return [(1.0, ("EXP-001", 2, "2.1")), (0.99, key)]

        finding = lookup_policy(question, east, embeddings=QueryOnly(), ranker=restricted_rank)
        assert finding.citation is None
        assert ranked_policy_candidates(question, east, QueryOnly(), ranker=restricted_rank) == []


def test_ranking_is_bounded_and_keeps_only_effective_authorized_sections():
    class EqualEmbeddings:
        def query(self, _text):
            return (1.0,)

        def passage(self, _text):
            return (1.0,)

    east = Principal("east-analyst", "harbor-finch", ("east",))
    candidates = ranked_policy_candidates(
        "Which policy applies?", east, EqualEmbeddings(),
    )
    assert [citation_key(candidate) for candidate in candidates] == [
        ("CS-002", 1, "2"),
        ("CS-003", 1, "1"),
        ("CS-003", 1, "2"),
        ("EXP-001", 2, "2.1"),
        ("EXP-002", 1, "2.1"),
    ]


@pytest.mark.anyio
async def test_pgvector_mode_propagates_a_stale_index_safely(tmp_path, monkeypatch):
    pytest.importorskip("psycopg")
    from opspilot.delivery_store import DeliveryStoreUnavailable

    class TestEmbeddings:
        def __init__(self, _path):
            pass

        def query(self, _text):
            return (1.0,)

    def unavailable(*_args):
        raise DeliveryStoreUnavailable("private database detail")

    monkeypatch.setenv("OPSPILOT_POLICY_MODE", "pgvector")
    monkeypatch.setattr("opspilot.policy_embeddings.PolicyEmbedder", TestEmbeddings)
    monkeypatch.setattr("opspilot.postgres_policies.PostgresPolicyRanker", lambda _settings: unavailable)
    app = create_app(run_db_path=tmp_path / "stale.sqlite3")
    payload = {"question": "What rule applies when I dine on a domestic work trip?"}
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            response = await client.post("/api/v1/policies/search", json=payload)
            assert response.status_code == 503
            assert "private" not in response.text
            response = await client.post("/api/v1/runs", json=payload, headers={"Idempotency-Key": "stale-vectors"})
            path = "/api/v1/runs/" + response.json()["run_id"]
            async with asyncio.timeout(5):
                assert "run.failed" in (await client.get(path + "/events")).text
            result = (await client.get(path)).json()
    assert result["error"] == "database_unavailable"
    assert result["result"] is None


@pytest.mark.anyio
async def test_cached_bge_model_on_policy_examples(tmp_path, monkeypatch):
    if os.environ.get("OPSPILOT_TEST_EMBEDDINGS") != "1":
        pytest.skip("Requires the cached BGE-small model and embeddings extra")
    monkeypatch.setenv("OPSPILOT_POLICY_MODE", "semantic")
    app = create_app(run_db_path=tmp_path / "bge.sqlite3")
    examples = (
        ("What policy sets how much I can claim for eating on a business trip within Singapore?", "EXP-001", "analyst"),
        ("What rule explains when an overloaded parcel sorting shift needs to tell the manager?", "WH-003", "analyst"),
        ("What policy says how soon to acknowledge an unhappy local customer?", "CS-002", "analyst"),
        ("What rule flags vendors whose incoming shipments are frequently late?", "SUP-002", "analyst"),
        ("What is the policy for manager sign-off and getting a vendor quotation before buying equipment?", "PROC-001", "analyst"),
        ("What rule flags vendors whose incoming shipments are frequently late?", None, "east-analyst"),
        ("What is the international customer complaint policy?", None, "analyst"),
        ("What is our international customs reimbursement policy?", None, "analyst"),
        ("What is the policy for booking hotels in Japan?", None, "analyst"),
        ("Where is the system maintenance marker?", None, "analyst"),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        for question, expected, actor in examples:
            response = await client.post(
                "/api/v1/policies/search", json={"question": question}, headers={"X-OpsPilot-Actor": actor},
            )
            assert response.status_code == 200
            finding = response.json()
            if expected is None:
                assert finding["citation"] is None, question
            else:
                expected_method = "phrase" if expected in {"EXP-001", "PROC-001"} else "semantic"
                assert finding["method"] == expected_method, question
                assert finding["citation"]["doc_key"] == expected, question
