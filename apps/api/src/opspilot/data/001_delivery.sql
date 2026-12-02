-- Initial schema for the dedicated synthetic OpsPilot database.
CREATE ROLE opspilot_reporting_owner NOLOGIN;
CREATE ROLE opspilot_analyst LOGIN CONNECTION LIMIT 4;
CREATE ROLE opspilot_east_analyst LOGIN CONNECTION LIMIT 4;

REVOKE ALL ON DATABASE opspilot FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE opspilot TO opspilot_analyst, opspilot_east_analyst;
ALTER ROLE opspilot_analyst SET default_transaction_read_only = on;
ALTER ROLE opspilot_east_analyst SET default_transaction_read_only = on;

CREATE SCHEMA opspilot_data;
CREATE SCHEMA reporting AUTHORIZATION opspilot_reporting_owner;

CREATE TABLE opspilot_data.shipments (
    shipment_id text PRIMARY KEY,
    org_id text NOT NULL,
    hub_id text NOT NULL CHECK (hub_id IN ('north', 'east', 'west')),
    promised_at timestamptz NOT NULL,
    delivered_at timestamptz,
    status text NOT NULL CHECK (status IN ('delivered', 'in_transit', 'cancelled')),
    delay_reason text
);

GRANT USAGE ON SCHEMA opspilot_data TO opspilot_reporting_owner;
GRANT SELECT (org_id, hub_id, promised_at, delivered_at, status, delay_reason)
    ON opspilot_data.shipments TO opspilot_reporting_owner;

-- Scope follows the authenticated login even when the caller omits query filters.
CREATE VIEW reporting.delivery_fact WITH (security_barrier = true) AS
SELECT org_id, hub_id,
       to_char(promised_at AT TIME ZONE 'Asia/Singapore', 'YYYY-MM') AS cohort_month,
       promised_at, delivered_at, delay_reason
FROM opspilot_data.shipments
WHERE status = 'delivered' AND delivered_at IS NOT NULL
  AND org_id = 'harbor-finch'
  AND (
      session_user = 'opspilot_analyst'
      OR (session_user = 'opspilot_east_analyst' AND hub_id = 'east')
  );
ALTER VIEW reporting.delivery_fact OWNER TO opspilot_reporting_owner;

GRANT USAGE ON SCHEMA reporting TO opspilot_analyst, opspilot_east_analyst;
GRANT SELECT ON reporting.delivery_fact TO opspilot_analyst, opspilot_east_analyst;
