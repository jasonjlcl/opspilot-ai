#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ! $1 =~ ^(fixture|postgres|postgres-monitoring)$ || ${2:-} != "" && ${2:-} != --wait ]]; then
    echo 'Usage: health-check.sh {fixture|postgres|postgres-monitoring} [--wait]' >&2
    exit 2
fi

# Each request uses the same proxy as the browser and writes no journal rows.
exec /usr/bin/python3 - "$1" "${2:-}" <<'PY'
from http.client import HTTPConnection, HTTPException
import json
import sys
from time import monotonic, sleep

profile, wait = sys.argv[1:]
mode = "synthetic-fixtures" if profile == "fixture" else "postgres-fixtures"


def fetch(path, question=None, *, metrics=False):
    port = 18080 if metrics else 18088
    connection = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        if question is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps({"question": question}),
                               {"Content-Type": "application/json", "X-OpsPilot-Actor": "analyst"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"{path} returned HTTP {response.status}")
        body = response.read()
        return body.decode() if metrics else json.loads(body)
    finally:
        connection.close()


def check():
    if fetch("/api/v1/health") != {"status": "ok", "mode": mode}:
        raise ValueError(f"expected the {mode} health response")
    delivery = fetch("/api/v1/analysis/delivery", "Why did our on-time delivery rate decrease last month?")
    counts = [(item["on_time"], item["eligible"]) for item in delivery["observations"]]
    if counts != [(930, 1000), (860, 1000)]:
        raise ValueError("fixture delivery totals did not match")
    if profile != "fixture":
        if "reporting.delivery_fact" not in delivery["evidence"]["query"]:
            raise ValueError("delivery evidence did not use the PostgreSQL view")
        policy = fetch("/api/v1/policies/search",
                       "What rule explains when an overloaded parcel sorting shift needs to tell the manager?")
        if policy["method"] != "semantic" or policy["citation"]["doc_key"] != "WH-003":
            raise ValueError("the semantic policy check did not return the escalation rule")
    if profile == "postgres-monitoring":
        metrics = fetch("/metrics", metrics=True)
        if "opspilot_postgres_up 1.0" not in metrics.splitlines():
            raise ValueError("the private metrics scrape did not confirm PostgreSQL availability")


deadline = monotonic() + (25 if wait else 0)
while True:
    try:
        check()
        print(f"Healthy ({mode}). Fixture queries passed through NGINX.")
        break
    except (OSError, HTTPException, ValueError, TypeError, KeyError) as error:
        if monotonic() >= deadline:
            sys.exit(f"Health check failed: {error}")
        sleep(0.5)
PY
