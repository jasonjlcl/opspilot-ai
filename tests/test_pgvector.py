import os
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

@pytest.fixture(scope="module")
def vector_database():
    if os.environ.get("OPSPILOT_TEST_PGVECTOR") != "1":
        pytest.skip("Requires a dedicated PostgreSQL database with pgvector and the cached BGE-small model")
    from opspilot.policy_embeddings import PolicyEmbedder
    from opspilot.policies import policy_corpus
    from opspilot.postgres_policies import publish_policy_vectors
    from opspilot.postgres_store import PostgresSettings

    settings = PostgresSettings.from_env()
    model = PolicyEmbedder(Path(os.environ.get("OPSPILOT_BGE_DIR", ".opspilot-runtime/bge-small-en-v1.5")))
    first = publish_policy_vectors(settings, model)
    assert first == len(policy_corpus())
    assert publish_policy_vectors(settings, model) == first
    return settings, model


@pytest.mark.postgres
def test_vector_reader_never_sees_restricted_raw_rows_or_wrong_revision(vector_database):
    from psycopg.errors import InsufficientPrivilege

    from opspilot.delivery import delivery_principal
    from opspilot.postgres_policies import PostgresPolicyRanker

    settings, model = vector_database
    rank = PostgresPolicyRanker(settings)
    query = model.query("What is the domestic meal reimbursement policy?")
    east = delivery_principal("east-analyst")
    for as_of, revision in ((date(2025, 11, 30), 1), (date(2025, 12, 1), 2)):
        assert rank(east, as_of, query)[0][1] == ("EXP-001", revision, "2.1")

    with settings.connect("opspilot_east_analyst") as connection:
        connection.read_only = False
        visible = {row[0] for row in connection.execute("SELECT doc_key FROM opspilot_policy.visible_embeddings")}
        assert "EXP-001" in visible
        assert {"SUP-002", "ADMIN-001"}.isdisjoint(visible)
        with pytest.raises(InsufficientPrivilege), connection.transaction():
            connection.execute("SELECT * FROM opspilot_policy.embeddings")
        with pytest.raises(InsufficientPrivilege), connection.transaction():
            connection.execute("UPDATE opspilot_policy.publication SET fingerprint = 'invalid'")


@pytest.mark.postgres
def test_local_and_postgres_retrieval_return_same_citation(vector_database):
    from opspilot.delivery import delivery_principal
    from opspilot.policies import lookup_policy
    from opspilot.postgres_policies import PostgresPolicyRanker

    settings, model = vector_database
    examples = (
        ("What rule explains when an overloaded parcel sorting shift needs to tell the manager?", "WH-003", "4"),
        ("What goes with a mileage claim when I drive my own car for work?", "EXP-002", "2.2"),
    )
    rank = PostgresPolicyRanker(settings)
    for actor in ("analyst", "east-analyst"):
        principal = delivery_principal(actor)
        for question, doc_key, section in examples:
            local = lookup_policy(question, principal, embeddings=model)
            database = lookup_policy(question, principal, embeddings=model, ranker=rank)
            assert database == local
            assert (database.citation.doc_key, database.citation.section) == (doc_key, section)


def test_postgres_ranker_uses_reader_and_never_ranks_an_unpublished_index(monkeypatch):
    pytest.importorskip("psycopg")
    from opspilot.delivery import delivery_principal
    from opspilot.delivery_store import DeliveryStoreUnavailable
    from opspilot.postgres_policies import PostgresPolicyRanker

    settings = MagicMock()
    connection = settings.connect.return_value.__enter__.return_value
    publication = MagicMock()
    publication.fetchone.return_value = ("stale",)
    ranking = MagicMock()
    ranking.fetchall.return_value = [("EXP-001", 2, "2.1", 0.75)]
    connection.execute.side_effect = [None, None, publication, None, None, publication, ranking]
    monkeypatch.setattr("opspilot.postgres_policies._publication_fingerprint", lambda: "current")
    principal = delivery_principal("east-analyst")
    as_of = date(2025, 12, 1)
    query = (1.0,) + (0.0,) * 383
    rank = PostgresPolicyRanker(settings)

    with pytest.raises(DeliveryStoreUnavailable):
        rank(principal, as_of, query)
    assert connection.execute.call_count == 3
    assert connection.read_only is True

    publication.fetchone.return_value = ("current",)
    assert rank(principal, as_of, query) == [(0.75, ("EXP-001", 2, "2.1"))]
    assert all(call.args == ("opspilot_east_analyst",) for call in settings.connect.call_args_list)
    statement, bindings = connection.execute.call_args.args
    assert "opspilot_policy.visible_embeddings" in statement
    assert bindings["organization"] == principal.organization
    assert bindings["as_of"] == as_of
    assert bindings["query"].startswith("[1.0,0.0,")
    assert bindings["limit"] == 5
