# OpsPilot operations on Ubuntu

Phase 4 turns the manual lab procedures into commands for an already deployed OpsPilot VM. The scripts are under [deploy/linux/ops](../deploy/linux/ops). The lab has a copy in `/opt/opspilot/operator/ops`.

| Command | What it checks or changes |
| --- | --- |
| `./health-check.sh postgres` | Checks the API mode through NGINX, compares the reference delivery totals, verifies evidence from PostgreSQL, and checks one semantic policy query. The `fixture` profile checks the fixture mode and delivery totals. These queries leave the run journal untouched. |
| `sudo ./backup.sh LABEL` | Takes a PostgreSQL dump and a separate online SQLite backup. Checks the dump list and the SQLite copy, writes SHA-256 checksums, and publishes a private backup directory under `/var/backups/opspilot/`. Use a fresh label for each backup. |
| `sudo ./verify-restore.sh LABEL` | Checks both backup files against the manifest. Restores into a temporary PostgreSQL instance reachable only through its private Unix socket and into a separate SQLite file. Checks policy and shipment data, the East reader's scope, and the restored journal. Removes the temporary files after PostgreSQL stops. |
| `sudo ./deploy.sh RELEASE PROFILE` | Switches to an existing root-owned release and the named `fixture`, `postgres`, or `postgres-monitoring` profile. Restarts OpsPilot and checks the new release before recording the previous one. Repeating an already active release only runs the health check. |
| `sudo ./deploy.sh --rollback` | Switches to the previously recorded release and profile, then verifies its health. The PostgreSQL database and SQLite journal stay in place during a release switch. |

## Install the scripts in an existing guest

From the repository root on Ubuntu, copy the scripts and their templates into a root-owned operator directory. Use a reviewed checkout. These commands assume the systemd services, NGINX, and the application release already exist. The backup and restore commands also need the Phase 3 PostgreSQL packages and cluster. [First Linux deployment](LINUX_DEPLOYMENT.md) · [Database setup](LINUX_DATABASE.md)

```sh
sudo install -d -m 0755 /opt/opspilot/operator/ops /opt/opspilot/operator/postgres
sudo install -m 0755 deploy/linux/ops/*.sh /opt/opspilot/operator/ops/
sudo install -m 0644 deploy/linux/ops/journal.py /opt/opspilot/operator/ops/
sudo install -m 0644 deploy/linux/{fixture,postgres,postgres-monitoring}.env.example /opt/opspilot/operator/
sudo install -m 0644 deploy/linux/postgres/restore_roles.sql /opt/opspilot/operator/postgres/
```

## Try the backup and restore check

Run on Ubuntu. The exit status is `0` when the command succeeds and nonzero when it fails. The directory is published only after both backups pass their initial checks.

```sh
cd /opt/opspilot/operator/ops
./health-check.sh postgres
label="practice-$(date +%Y%m%d-%H%M%S)"
sudo ./backup.sh "$label"
sudo ./verify-restore.sh "$label"
```

A failed checksum stops before a temporary database starts. A passed restore establishes that these files can be opened and checked on this VM. The two backups are separate snapshots and run on demand. Backups held on the same VM do not cover loss of the virtual disk. [PostgreSQL dump and restore](https://www.postgresql.org/docs/18/backup-dump.html) · [SQLite online backup](https://www.sqlite.org/backup.html)

## Deploy or roll back

Use the [locked build procedure](LINUX_DEPLOYMENT.md#build-a-release-on-ubuntu) to prepare a candidate under `/opt/opspilot/releases/<release>`. Publish the release as root-owned with group and other write access removed. During a planned window, run the first command with the candidate name and profile. Use the second when you intend to return to the previous release.

```sh
cd /opt/opspilot/operator/ops
sudo ./deploy.sh YOUR_BUILT_RELEASE postgres
sudo ./deploy.sh --rollback
```

The switch takes a lock so two operators cannot deploy at the same time. It records the old release before replacing the symlink and environment file. If a switch exits early or the health check fails, it attempts to restore that release. If the process is cut off before it can recover, the next deploy invocation first checks the pending record. If recovery cannot pass its health check, read the OpsPilot unit logs and inspect `/var/lib/opspilot-ops/pending` from an administrator session. The pending record gives the earlier release and profile.

Exercise to try on the lab. Run a health check and look at its exit status with `echo "$?"`. Then explain why a successful HTTP health response can coexist with a broken database query, and which check in the script detects that.

## Recorded verification

On 7 December 2026, both a fresh Phase 4 backup and the retained Phase 3 backup passed restore verification. The scripts rejected a duplicate label, a missing release, and a disposable copy with a changed checksum. Repeating the active release kept the same API process. The fixture switch and rollback to PostgreSQL preserved the saved journal. The browser reopened a saved policy investigation and simulated purchase receipt afterward. The scripted rollback was exercised by request. The Phase 6 rehearsal later measured process restart and a separate database and journal restore. [Reliability runbook](LINUX_RELIABILITY.md) · [Milestone record](../PLANS.md#linux-lab-phase-4)
