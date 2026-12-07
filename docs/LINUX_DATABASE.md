# PostgreSQL and recovery in the Ubuntu lab

The Ubuntu deployment uses native PostgreSQL 18.7 and pgvector 0.8.7 for the synthetic shipment and policy readers. The application still uses SQLite for capacity reads and for the journal with investigations, events, and simulated purchase receipts. Cached BGE-small embeddings run on the guest CPU. Delivery intent stays deterministic.

| Component | Location or boundary |
| --- | --- |
| Live PostgreSQL cluster | `18/opspilot`, guest loopback port `55433`, with SCRAM authentication for the assigned application database roles |
| API runtime | `/etc/opspilot/pg-readers` contains only the all-hub and East-only reader credentials |
| Maintenance | Peer authentication for the PostgreSQL operating-system account. The setup role has login disabled outside maintenance. Maintenance files are root-owned. |
| SQLite journal | `/var/lib/opspilot/runs.sqlite3`, protected by the application account and the systemd state directory |
| Restore drill | Separate manual cluster `18/opspilotrestore` on loopback port `55434`, stopped after verification, plus a separate restored SQLite file |

The guest had neither PostgreSQL nor Docker installed. Native packages avoided adding a container network and preserved version parity with the existing Compose profile. The deployment uses a dedicated PostgreSQL cluster, with 20 connections and 128 MiB shared buffers. The application opens bounded, read-only connections as the selected reader. Its database view imposes East-only scope even if an analyst query omits a hub filter. [Ubuntu ARM64 package source](https://www.postgresql.org/download/linux/ubuntu/) · [Database reader](../apps/api/src/opspilot/postgres_store.py) · [Mac Compose profile](SETUP_GUIDE.md#pgvector-policy-search)

## Prepare and publish

Use PostgreSQL's signed PGDG Ubuntu 24.04 ARM64 source and the major-specific `postgresql-18` and `postgresql-18-pgvector` packages. On a guest with no existing installation, install `postgresql-common` first and set `create_main_cluster = false` in a dedicated file in `/etc/postgresql-common/createcluster.d/` before installing the server. Protect other clusters on a shared guest. Inspect `pg_lsclusters` and choose an unused port before creating a cluster. Set the listener in PostgreSQL configuration as `listen_addresses = '127.0.0.1'` with single quotes, then install the [lab authentication rules](../deploy/linux/postgres/pg_hba.conf) before starting it. Cluster name and port are flags to `pg_createcluster`. A named live cluster can start at boot. Give a restore cluster `--start-conf=manual`. [PostgreSQL authentication rules](https://www.postgresql.org/docs/18/auth-pg-hba-conf.html)

Build a separate release using the [Ubuntu deployment process](LINUX_DEPLOYMENT.md#build-a-release-on-ubuntu). Include both `uv sync --locked --extra postgres --extra embeddings` extras and place the two verified BGE files in its `policy-model` directory. The publisher and API must use the same model files and policy corpus. [Pinned artifacts](SETUP_GUIDE.md#semantic-policy-search)

Use an administrator shell with a private `OPSPILOT_PG_SECRET_DIR`. Generate the credentials with the existing bootstrap command. Through a peer-authenticated PostgreSQL session, create the setup account and database with `CREATE ROLE opspilot_admin LOGIN SUPERUSER` and `CREATE DATABASE opspilot OWNER opspilot_admin`. The setup account provisions the views and installs pgvector. Run the [password loader](../deploy/linux/postgres/set_pg_password.py) as the PostgreSQL OS account with the server port and role as arguments. Redirect standard input from the matching private password file so the value stays out of command arguments. Run these commands from the built release.

```sh
export PYTHONPATH=apps/api/src
export OPSPILOT_PG_PORT=55433
export OPSPILOT_BGE_DIR="$PWD/policy-model"
# Set OPSPILOT_PG_SECRET_DIR to the private maintenance directory first.
.venv/bin/python -m opspilot.bootstrap_postgres --prepare-secrets
# Create the setup role and DB and set its password over the local admin socket.
.venv/bin/python -m opspilot.bootstrap_postgres
.venv/bin/python -m opspilot.postgres_policies
OPSPILOT_TEST_POSTGRES=1 OPSPILOT_TEST_PGVECTOR=1 OPSPILOT_TEST_EMBEDDINGS=1 .venv/bin/python -m pytest -q
```

Disable the setup login with `ALTER ROLE opspilot_admin NOLOGIN` in a peer-authenticated administrator session after provisioning and tests. Copy only the two reader files to the service-owned `/etc/opspilot/pg-readers` directory. Use mode 0700 for that directory and 0600 for the files. The [database profile](../deploy/linux/postgres.env.example) shows runtime settings. Retain the original release and environment file until tunneled checks pass. The health endpoint reports `postgres-fixtures`. Confirm that a fresh delivery run uses `reporting.delivery_fact` and a semantic policy question returns a citation. For a rollback, restore the earlier release symlink and fixture environment and restart the API. The SQLite journal path stays the same.

## Backup and restore practice

Run a PostgreSQL dump and a SQLite online backup as separate operations. An application rollback and a database restore are separate decisions. A dump contains schema, fixture data, stored vectors, and grants. PostgreSQL login roles and credentials need separate provisioning. The SQLite backup contains the run and purchase journal. Store backup files under a private operator-owned directory with mode 0700. [PostgreSQL logical backup](https://www.postgresql.org/docs/18/backup-dump.html) · [SQLite online backup API](https://www.sqlite.org/backup.html)

1. **PostgreSQL backup.** Use the PostgreSQL OS account over the local socket. Run `pg_dump -p 55433 --format=custom --create --dbname=opspilot` with output redirected to a new private file. Verify its table of contents with `pg_restore --list` and record a SHA-256 checksum.
2. **PostgreSQL restore.** In a new loopback-only cluster on port 55434, run [the role provisioning SQL](../deploy/linux/postgres/restore_roles.sql) as the local administrator. Set fresh reader passwords for a real recovery, or use isolated lab credentials for a disposable drill. From the local admin socket, run `pg_restore -p 55434 --create --exit-on-error --dbname=postgres` with input from the trusted dump. Compare shipment and vector contents, check the publication fingerprint, and verify that East-only scope and raw-table denial survived. Stop the restore cluster after the drill.
3. **SQLite backup and restore.** Use Python's `sqlite3.Connection.backup()` from the live journal opened with `mode=ro` into a new file. Repeat from the backup into a separate restore file. Verify both with `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and a logical contents comparison. Check for the expected investigation, event records and simulation receipt before considering any live replacement. The [operations commands](LINUX_OPERATIONS.md#try-the-backup-and-restore-check) run this drill on demand.

## Recorded on Ubuntu

- **68/68 Python tests passed**, including **7/7** live database tests. The cached BGE model produced 384-dimensional CPU embeddings on ARM64. The pgvector fresh holdout returned **9/10** expected citations and correctly abstained in **6/6** negative cases. The expected clause reached the top five in **10/10** answerable cases.
- The separate restore matched **2,004** shipment rows and **27** vectors, their contents, the stored publication fingerprint, and the extension version. An East-only login remained read-only and could not query the raw shipment table.
- The restored SQLite copy retained **4** investigations, **25** events and **1** simulation receipt at the time of the backup. Integrity and foreign key checks passed.
- Browser verification after cutover reproduced the delivery totals, retrieved a semantic policy citation, rendered the East capacity reading and reopened the existing simulated receipt. The database port rejected a connection via the guest's network address. [Milestone record](../PLANS.md#linux-lab-phase-3)
