CREATE SCHEMA IF NOT EXISTS opspilot_vector;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA opspilot_vector;
CREATE SCHEMA IF NOT EXISTS opspilot_policy;

CREATE TABLE IF NOT EXISTS opspilot_policy.publication (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    fingerprint text NOT NULL
);

CREATE TABLE IF NOT EXISTS opspilot_policy.embeddings (
    org_id text NOT NULL,
    doc_key text NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    section text NOT NULL,
    effective_from date NOT NULL,
    effective_until date CHECK (effective_until > effective_from),
    reader_roles text[] NOT NULL,
    embedding opspilot_vector.vector(384) NOT NULL,
    PRIMARY KEY (org_id, doc_key, revision, section)
);

CREATE OR REPLACE VIEW opspilot_policy.visible_embeddings WITH (security_barrier = true) AS
SELECT org_id, doc_key, revision, section, effective_from, effective_until, embedding
FROM opspilot_policy.embeddings
WHERE session_user::text = ANY (reader_roles);

GRANT USAGE ON SCHEMA opspilot_policy, opspilot_vector TO opspilot_analyst, opspilot_east_analyst;
GRANT SELECT ON opspilot_policy.publication, opspilot_policy.visible_embeddings
    TO opspilot_analyst, opspilot_east_analyst;
