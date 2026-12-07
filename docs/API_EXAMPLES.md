# OpsPilot AI local API examples

Start the fixture API using the [setup guide](SETUP_GUIDE.md#start-the-demo), then run these commands from the project directory. Requests use the synthetic demo identities and a loopback connection. FastAPI also serves the [interactive OpenAPI reference](http://127.0.0.1:8000/docs).

## Create and reopen a delivery investigation

```sh
RUN_ID="$(
  curl --noproxy '*' -fsS 'http://127.0.0.1:8000/api/v1/runs' \
    -H 'Content-Type: application/json' -H 'X-OpsPilot-Actor: analyst' \
    -H 'Idempotency-Key: portfolio-delivery-v1' \
    -d '{"question":"Why did our on-time delivery rate decrease last month?"}' |
    .venv/bin/python -c 'import json, sys; print(json.load(sys.stdin)["run_id"])'
)"

curl --noproxy '*' -fsSN "http://127.0.0.1:8000/api/v1/runs/${RUN_ID}/events" \
  -H 'X-OpsPilot-Actor: analyst'

curl --noproxy '*' -fsS "http://127.0.0.1:8000/api/v1/runs/${RUN_ID}" \
  -H 'X-OpsPilot-Actor: analyst'
```

Creation returns HTTP 202. The worker saves a terminal event and the final result separately. Results contain **930/1,000** on time in November, **860/1,000** in December, and **−7.0** percentage points. To resume a disconnected event stream, send the last received sequence as `Last-Event-ID`. If a retry uses the same key and question, it returns the same run. A different question with that key returns HTTP 409.

## Export scoped results

```sh
curl --noproxy '*' -fsS "http://127.0.0.1:8000/api/v1/runs/${RUN_ID}/report?format=csv" \
  -H 'X-OpsPilot-Actor: analyst' -o delivery.csv

curl --noproxy '*' -fsS "http://127.0.0.1:8000/api/v1/runs/${RUN_ID}/report?format=html" \
  -H 'X-OpsPilot-Actor: analyst' -o delivery.html

curl --noproxy '*' -sS -o /dev/null -w 'East-only export status %{http_code}\n' \
  "http://127.0.0.1:8000/api/v1/runs/${RUN_ID}/report" -H 'X-OpsPilot-Actor: east-analyst'
```

The CSV carries monthly facts and source IDs. The printable HTML includes the normalized query and any policy citation the requester can still read. The East-only request above returns HTTP 404. A run that does not contain a completed delivery comparison returns HTTP 409 to its owner.

## Check a dated meal amount

```sh
curl --noproxy '*' -fsS 'http://127.0.0.1:8000/api/v1/policies/search' \
  -H 'Content-Type: application/json' -H 'X-OpsPilot-Actor: analyst' \
  -d '{"question":"Does a SGD 130 domestic meal comply on Dec 10, 2025?"}'
```

The applicable clause is EXP-001 v2 §2.1. The response includes `meal_cap` with 13,000 amount cents, 12,000 cap cents, and verdict `above_cap`. A `within_cap` verdict describes the monetary cap. Receipt requirements remain visible in the citation.

## Check the purchase quote requirement

```sh
curl --noproxy '*' -sS -i 'http://127.0.0.1:8000/api/v1/purchases' \
  -H 'Content-Type: application/json' -H 'X-OpsPilot-Actor: east-analyst' \
  -H 'Idempotency-Key: portfolio-quote-v1' \
  -d '{"hub":"east","supplier":"Anchor Cartons","description":"Synthetic cartons","amount_cents":250000}'
```

This request returns HTTP 422 with the quote requirement and the PROC-001 v1 §3.2 policy citation. It creates no proposal. Submit again with `"quote_ref":"Q-DEMO-001"` to create a pending proposal. An eligible East manager can post an `approve` or `reject` decision to `/api/v1/purchases/{proposal_id}/decision` using the returned revision and payload hash. The local simulator owns the effect, and replay returns the existing receipt.
