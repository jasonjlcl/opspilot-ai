"""Publish and rank embeddings for the local PostgreSQL policy fixture."""

import argparse
import json
import os
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from importlib.resources import files
from math import isfinite
from pathlib import Path

from psycopg import Error, IsolationLevel

from .delivery import delivery_principal
from .delivery_store import DeliveryStoreUnavailable, Principal
from .policies import POLICY_CANDIDATE_LIMIT, CitationKey, PolicyEmbeddings, citation_key, passage_text, policy_corpus
from .policy_embeddings import MODEL_FINGERPRINT, PolicyEmbedder
from .postgres_store import ADMIN_ROLE, READER_ROLES, PostgresSettings

_RANK = """
WITH eligible AS MATERIALIZED (
    SELECT doc_key, revision, section, embedding
    FROM opspilot_policy.visible_embeddings
    WHERE org_id = %(organization)s AND effective_from <= %(as_of)s
      AND (effective_until IS NULL OR %(as_of)s < effective_until)
)
SELECT doc_key, revision, section,
       1 - (embedding OPERATOR(opspilot_vector.<=>) %(query)s::opspilot_vector.vector) AS score
FROM eligible
ORDER BY score DESC, doc_key, revision, section
LIMIT %(limit)s
"""
_INSERT = """
INSERT INTO opspilot_policy.embeddings
    (org_id, doc_key, revision, section, effective_from, effective_until, reader_roles, embedding)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s::opspilot_vector.vector)
"""


def _vector_literal(vector: tuple[float, ...]) -> str:
    if len(vector) != 384 or not all(isfinite(value) for value in vector) or not any(vector):
        raise ValueError("Expected a finite, nonzero 384-dimensional policy embedding")
    return json.dumps(vector, allow_nan=False, separators=(",", ":"))


def _publication_fingerprint() -> str:
    manifest = files("opspilot").joinpath("data", "policies", "manifest.json").read_bytes()
    return sha256(MODEL_FINGERPRINT.encode() + b"\n" + manifest).hexdigest()


@dataclass(frozen=True, slots=True)
class PostgresPolicyRanker:
    settings: PostgresSettings

    def __call__(
        self, principal: Principal, as_of: date, query: tuple[float, ...],
    ) -> list[tuple[float, CitationKey]]:
        try:
            with self.settings.connect(READER_ROLES[principal.actor]) as connection:
                connection.read_only = True
                connection.isolation_level = IsolationLevel.REPEATABLE_READ
                connection.execute("SET LOCAL statement_timeout = '2s'")
                connection.execute("SET LOCAL lock_timeout = '500ms'")
                published = connection.execute("SELECT fingerprint FROM opspilot_policy.publication").fetchone()
                if published != (_publication_fingerprint(),):
                    raise DeliveryStoreUnavailable
                rows = connection.execute(_RANK, {
                    "organization": principal.organization, "as_of": as_of, "query": _vector_literal(query),
                    "limit": POLICY_CANDIDATE_LIMIT,
                }).fetchall()
        except (OSError, ValueError, Error) as exc:
            raise DeliveryStoreUnavailable from exc
        return [(score, (doc_key, revision, section)) for doc_key, revision, section, score in rows]


def publish_policy_vectors(settings: PostgresSettings, embeddings: PolicyEmbeddings) -> int:
    rows = []
    for policy in policy_corpus():
        entry = policy.entry
        roles = sorted(
            READER_ROLES[actor] for actor in entry.actors
            if actor in READER_ROLES and delivery_principal(actor).organization == entry.organization
        )
        rows.append((
            entry.organization, *citation_key(policy.citation), entry.effective_from, entry.effective_until,
            roles, _vector_literal(embeddings.passage(passage_text(policy.citation))),
        ))
    schema = files("opspilot").joinpath("data", "002_policy_vectors.sql").read_text(encoding="utf-8")
    with settings.connect(ADMIN_ROLE) as connection:
        connection.execute("SET LOCAL lock_timeout = '5s'")
        connection.execute("SELECT pg_advisory_xact_lock(20251202)")
        connection.execute(schema)
        connection.execute("DELETE FROM opspilot_policy.embeddings")
        with connection.cursor() as cursor:
            cursor.executemany(_INSERT, rows)
        connection.execute(
            """INSERT INTO opspilot_policy.publication (singleton, fingerprint) VALUES (true, %s)
            ON CONFLICT (singleton) DO UPDATE SET fingerprint = EXCLUDED.fingerprint""",
            (_publication_fingerprint(),),
        )
    return len(rows)


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    directory = Path(os.environ.get("OPSPILOT_BGE_DIR", ".opspilot-runtime/bge-small-en-v1.5"))
    try:
        count = publish_policy_vectors(PostgresSettings.from_env(), PolicyEmbedder(directory))
    except (Error, OSError, ValueError):
        raise SystemExit("Policy vector publication failed. Check the local PostgreSQL schema and BGE files.") from None
    print(f"Published {count} synthetic policy vectors to local PostgreSQL.")


if __name__ == "__main__":
    main()
