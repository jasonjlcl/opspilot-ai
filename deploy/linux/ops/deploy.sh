#!/usr/bin/env bash
set -euo pipefail
umask 077

ops_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
releases=/opt/opspilot/releases
current=/opt/opspilot/current
environment=/etc/opspilot/fixture.env
state=/var/lib/opspilot-ops

fail() {
    echo "$*" >&2
    exit 1
}

valid_release() {
    local name=$1 path unsafe
    [[ $name =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$ ]] || return 1
    path="$releases/$name"
    [[ -d $path && $(realpath -e "$path") == "$path" && -x $path/.venv/bin/python &&
       -s $path/apps/web/dist/index.html ]] || return 1
    unsafe=$(find "$path" -xdev ! -type l \( ! -uid 0 -o -perm /022 \) -print -quit) || return 1
    [[ -z $unsafe ]]
}

valid_profile() {
    [[ $1 == fixture || $1 == postgres || $1 == postgres-monitoring ]]
}

switch_release() {
    local release=$1 profile=$2 link_dir config status=0
    link_dir=$(mktemp -d /opt/opspilot/.switch.XXXXXX) || return 1
    config=$(mktemp /etc/opspilot/.switch.XXXXXX) || { rmdir -- "$link_dir"; return 1; }
    ln -s -- "$releases/$release" "$link_dir/current" &&
        install -m 0600 "$ops_dir/../$profile.env.example" "$config" &&
        mv -Tf -- "$link_dir/current" "$current" &&
        mv -Tf -- "$config" "$environment" || status=$?
    rm -f -- "$config" "$link_dir/current"
    rmdir -- "$link_dir"
    return "$status"
}

restore_pending() {
    local name profile extra
    read -r name profile extra < "$state/pending" || return 1
    [[ -z $extra ]] && valid_release "$name" && valid_profile "$profile" &&
        switch_release "$name" "$profile" &&
        systemctl restart opspilot.service &&
        "$ops_dir/health-check.sh" "$profile" --wait &&
        rm -- "$state/pending"
}

if [[ $# != 2 && ! ( $# == 1 && $1 == --rollback ) ]]; then
    echo 'Usage: deploy.sh RELEASE {fixture|postgres|postgres-monitoring} | deploy.sh --rollback' >&2
    exit 2
fi

[[ $EUID == 0 ]] || fail 'Run the release switch with sudo on the Ubuntu guest.'
install -d -m 0700 "$state"
exec 9>"$state/lock"
flock -n 9 || fail 'Another release switch is in progress.'
if [[ -f $state/pending ]]; then
    echo 'Recovering the prior interrupted release switch.'
    restore_pending || fail 'Recovery failed. The pending release record was preserved.'
fi

if [[ $1 == --rollback ]]; then
    [[ -f $state/previous ]] || fail 'No previous release is recorded.'
    read -r target profile extra < "$state/previous"
    [[ -z $extra ]] || fail 'The previous release record is malformed.'
else
    target=$1
    profile=$2
fi
valid_release "$target" || fail 'Target must be a complete root-owned release in /opt/opspilot/releases.'
valid_profile "$profile" || fail 'Expected the fixture, postgres or postgres-monitoring profile.'
if [[ $profile == postgres || $profile == postgres-monitoring ]]; then
    [[ -s $releases/$target/policy-model/model.onnx &&
       -s $releases/$target/policy-model/tokenizer.json ]] ||
        fail 'The PostgreSQL profile requires both pinned policy model files.'
fi

active=$(readlink -- "$current") || fail 'An existing active release is required.'
old=${active##*/}
[[ $active == "$releases/$old" ]] && valid_release "$old" || fail 'The active release did not pass preflight.'
if cmp -s "$environment" "$ops_dir/../fixture.env.example"; then
    old_profile=fixture
elif cmp -s "$environment" "$ops_dir/../postgres.env.example"; then
    old_profile=postgres
elif cmp -s "$environment" "$ops_dir/../postgres-monitoring.env.example"; then
    old_profile=postgres-monitoring
else
    fail 'The current environment is not a supported profile. Review it before switching.'
fi

if [[ $target == "$old" && $profile == "$old_profile" ]]; then
    "$ops_dir/health-check.sh" "$profile"
    echo "Already active: $target ($profile)."
    exit
fi

printf '%s %s\n' "$old" "$old_profile" > "$state/.pending"
mv -Tf -- "$state/.pending" "$state/pending"
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'if [[ -f $state/pending ]]; then
    echo "Restoring the previous release after an incomplete switch." >&2
    restore_pending || echo "Recovery needs attention. The pending release record was preserved." >&2
fi' EXIT

switch_release "$target" "$profile"
systemctl restart opspilot.service
"$ops_dir/health-check.sh" "$profile" --wait
mv -Tf -- "$state/pending" "$state/previous"
echo "Active: $target ($profile)."
