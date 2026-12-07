#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 1 || ! $1 =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$ ]]; then
    echo 'Usage: verify-restore.sh LABEL' >&2
    exit 2
fi
[[ $EUID == 0 ]] || { echo 'Run the restore check with sudo on the Ubuntu guest.' >&2; exit 1; }

ops_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
backup="/var/backups/opspilot/$1"
pg_bin=/usr/lib/postgresql/18/bin
[[ -d $backup && ! -L $backup && $(stat -c '%u:%a' "$backup") == 0:700 ]] ||
    { echo 'Expected a private OpsPilot backup directory.' >&2; exit 1; }
for item in opspilot.dump runs.sqlite3 SHA256SUMS; do
    [[ -f $backup/$item && ! -L $backup/$item ]] ||
        { echo "Missing backup file: $item" >&2; exit 1; }
done
for item in opspilot.dump runs.sqlite3; do
    # Support both the relative paths and the original lab backup manifest.
    expected=$(awk -v f="$item" -v full="$backup/$item" '$2==f || $2==full {print $1}' "$backup/SHA256SUMS")
    actual=$(sha256sum -- "$backup/$item")
    [[ $expected == "${actual%% *}" ]] || { echo "Checksum failed for $item." >&2; exit 1; }
done

scratch=$(mktemp -d /var/tmp/opspilot-restore.XXXXXX)
cleanup() {
    if [[ -f $scratch/data/postmaster.pid ]]; then
        if ! runuser -u postgres -- "$pg_bin/pg_ctl" -D "$scratch/data" -m fast -w stop >/dev/null; then
            echo "Could not stop the disposable server. Preserved $scratch." >&2
            return 1
        fi
    fi
    rm -rf -- "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
chmod 0711 "$scratch"
install -d -o postgres -g postgres -m 0700 "$scratch"/{data,socket}
/usr/bin/python3 "$ops_dir/journal.py" verify "$backup/runs.sqlite3" "$scratch/runs.sqlite3"

runuser -u postgres -- "$pg_bin/initdb" -D "$scratch/data" --locale=C.UTF-8 \
    --auth-local=peer --auth-host=scram-sha-256 > "$scratch/initdb.log"
runuser -u postgres -- "$pg_bin/pg_ctl" -D "$scratch/data" -l "$scratch/data/server.log" -w \
    -o "-c listen_addresses='' -c unix_socket_directories=$scratch/socket -p 55435 -c shared_buffers=32MB -c max_connections=12" start >/dev/null
socket="$scratch/socket"
runuser -u postgres -- "$pg_bin/psql" -X -q -v ON_ERROR_STOP=1 -h "$socket" -p 55435 -d postgres \
    < "$ops_dir/../postgres/restore_roles.sql"
runuser -u postgres -- "$pg_bin/pg_restore" --no-password --host="$socket" --port=55435 --create \
    --exit-on-error --dbname=postgres < "$backup/opspilot.dump"

checked=$(runuser -u postgres -- "$pg_bin/psql" -X -tAq -v ON_ERROR_STOP=1 -h "$socket" -p 55435 -d opspilot <<'SQL'
SELECT EXISTS (SELECT FROM pg_extension WHERE extname = 'vector')
   AND EXISTS (SELECT FROM opspilot_data.shipments)
   AND EXISTS (SELECT FROM opspilot_policy.embeddings)
   AND EXISTS (SELECT FROM opspilot_policy.publication)
   AND NOT (SELECT rolcanlogin FROM pg_roles WHERE rolname = 'opspilot_admin');
SET SESSION AUTHORIZATION opspilot_east_analyst;
SELECT EXISTS (SELECT FROM reporting.delivery_fact)
   AND NOT EXISTS (SELECT FROM reporting.delivery_fact WHERE hub_id <> 'east')
   AND EXISTS (SELECT FROM opspilot_policy.visible_embeddings)
   AND NOT has_schema_privilege(current_user, 'opspilot_data', 'USAGE');
SQL
)
[[ $checked == $'t\nt' ]] || { echo 'The restored database failed data or scope checks.' >&2; exit 1; }
echo "Restore verified for $1: PostgreSQL fixtures, East Hub scope, and the SQLite journal."
