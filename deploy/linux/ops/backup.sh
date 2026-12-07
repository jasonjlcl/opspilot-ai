#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 1 || ! $1 =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$ ]]; then
    echo 'Usage: backup.sh LABEL' >&2
    exit 2
fi
[[ $EUID == 0 ]] || { echo 'Run the backup with sudo on the Ubuntu guest.' >&2; exit 1; }

ops_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
backups=/var/backups/opspilot
target="$backups/$1"
pg_bin=/usr/lib/postgresql/18/bin

install -d -m 0700 "$backups"
exec 9>"$backups/.lock"
flock -n 9 || { echo 'Another OpsPilot backup is running.' >&2; exit 1; }
[[ ! -e $target && ! -L $target ]] || { echo "Backup label already exists: $1" >&2; exit 1; }

stage=$(mktemp -d "$backups/.pending.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
runuser -u postgres -- "$pg_bin/pg_dump" --no-password --host=/run/postgresql --port=55433 \
    --format=custom --create --dbname=opspilot > "$stage/opspilot.dump"
"$pg_bin/pg_restore" --list "$stage/opspilot.dump" > "$stage/opspilot.contents"
/usr/bin/python3 "$ops_dir/journal.py" backup /var/lib/opspilot/runs.sqlite3 "$stage/runs.sqlite3"
(
    cd "$stage"
    sha256sum -- opspilot.dump runs.sqlite3 > SHA256SUMS
    sha256sum --check SHA256SUMS
)
mv -T -- "$stage" "$target"
echo "Backup ready: $target"
