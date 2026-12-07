-- Run only in a new disposable OpsPilot cluster before restoring the dump.
-- Set fresh reader passwords separately before validating the restored views.
CREATE ROLE opspilot_admin SUPERUSER NOLOGIN;
CREATE ROLE opspilot_reporting_owner NOLOGIN;
CREATE ROLE opspilot_analyst LOGIN CONNECTION LIMIT 4;
CREATE ROLE opspilot_east_analyst LOGIN CONNECTION LIMIT 4;
ALTER ROLE opspilot_analyst SET default_transaction_read_only = on;
ALTER ROLE opspilot_east_analyst SET default_transaction_read_only = on;
