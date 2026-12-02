#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

case "${1:-}" in
    "") export OPSPILOT_TEST_EMBEDDINGS=0 ;;
    --cached-model) export OPSPILOT_TEST_EMBEDDINGS=1 ;;
    *) printf 'Usage: %s [--cached-model]\n' "$0" >&2; exit 2 ;;
esac

export PYTHONPATH=apps/api/src
export OPSPILOT_DB_BACKEND=fixture OPSPILOT_INTENT_MODE=fixture OPSPILOT_POLICY_MODE=fixture
export OPSPILOT_TEST_POSTGRES=0 OPSPILOT_TEST_PGVECTOR=0
export npm_config_offline=true
unset OPSPILOT_METRICS_FILE

.venv/bin/python -m pytest -q -rs
uv --no-cache lock --check --offline
npm --prefix apps/web run build
.venv/bin/python -m opspilot.evaluate_delivery
.venv/bin/python -m opspilot.evaluate_workflows
if [ "$OPSPILOT_TEST_EMBEDDINGS" = 1 ]; then
    .venv/bin/python -m opspilot.evaluate_workflows --policy-mode semantic
    .venv/bin/python -m opspilot.evaluate_policies --expanded
    .venv/bin/python -m opspilot.evaluate_policies --holdout
    .venv/bin/python -m opspilot.evaluate_policies --fresh-holdout
fi
