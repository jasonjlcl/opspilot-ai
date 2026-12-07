# Local setup and verification

The default workspace uses deterministic rules, in-memory SQLite reads and a private SQLite journal. It needs neither model files nor a database service. The commands below use a POSIX-style shell and run from the repository root. The recorded release used Python 3.13, uv, Node 26 and npm on macOS.

[Start the demo](#start-the-demo) · [Delivery intent model](#local-delivery-intent-checking) · [Semantic policy search](#semantic-policy-search) · [PostgreSQL](#postgresql-delivery-reader) · [pgvector](#pgvector-policy-search) · [Verification](#verify-locally)

For the private Ubuntu VM deployment, use the [Linux deployment guide](LINUX_DEPLOYMENT.md).

## Start the demo

Install dependencies from the checked-in Python and frontend lockfiles. The standard Python environment includes the MCP SDK used by the purchase simulator. [MCP Python SDK](https://pypi.org/project/mcp/1.30.0/)

```sh
uv sync --locked
npm --prefix apps/web ci
```

In one terminal, start the API on loopback.

```sh
uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

In a second terminal, start the frontend.

```sh
npm --prefix apps/web run dev
```

Open the workspace, keep **Analyst · All hubs** selected and run the prefilled question. The reference result is 93.0% on time in November 2025 and 86.0% in December. The fixture clock for relative dates is 8 January 2026. Stop each server with Ctrl-C. [Local workspace](http://127.0.0.1:5173) · [Two-minute walkthrough](../README.md#two-minute-walkthrough)

**Inspect and recover a run.** Open **Investigation progress** for the saved steps or **View executed SQL** for the query. **Download CSV** exports the monthly totals. **Download printable report** saves HTML with the scope, query and any still-accessible policy citation. Reload and select a question in **Recent investigations** to reopen it. Try the East-only analyst against North Hub to see the scope denial. “Why did it drop?” asks for clarification.

**Try other policy questions.** **Look up meal policy** returns EXP-001 v2 §2.1. A question about the domestic meal cap on 10 November 2025 returns v1. “Show INV-001 section 2.1” selects the current demo revision. Add “as of 2025-12-14” for the earlier rule. **Compare delivery and check policy** returns both the trend and the escalation clause. Document grants and effective dates apply before matching, and saved citations are checked again when reopened. [Retrieval design](RAG_DESIGN.md#current-implementation)

**Local state.** Shipment and capacity reads use synthetic data. Progress, questions, results, proposals and receipts persist at `.opspilot-state/runs.sqlite3`. Set `OPSPILOT_RUN_DB` to a separate private file to isolate a session. Use synthetic inputs and keep services on loopback. The frontend proxies API calls to port 8000 by default. [API examples](API_EXAMPLES.md)

To print just the reference delivery result using Python 3.13 and its standard library, run this without starting either server.

```sh
PYTHONPATH=apps/api/src python3 -B -m opspilot
```

## Local delivery intent checking

Ollama can ask Qwen3 4B to confirm a delivery comparison or request clarification after the app validates the scope and dates. Set up the binary and cache the `qwen3:4b` model before using this mode. The release record identifies the tested Ollama 0.40.19 archive, quantization and model digest. The following reproduces its CPU configuration when the executable and model cache are in the indicated directories. For an existing installation, substitute the executable path and the directory containing that installation's cached models. [Recorded configuration and timings](../PLANS.md#on-device-model-evidence) · [Ollama local mode](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_MODELS="$PWD/.opspilot-runtime/models" LLAMA_ARG_DEVICE=none \
  .opspilot-runtime/ollama-v0.40.19/ollama serve
```

If this is a new cache, leave the server running and run `OLLAMA_HOST=127.0.0.1:11434 .opspilot-runtime/ollama-v0.40.19/ollama pull qwen3:4b` once during network-enabled setup. A model tag can change. Compare its digest with the release record when reproducing timings.

In a second terminal, check the cached model with the fixed synthetic classification prompt. The command validates the JSON response and reports token counts and timings. The smoke command accepts `--port` for a different loopback port. The application uses port 11434.

```sh
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.ollama_smoke --cpu
```

Replace the default API launch command with the following and use the same frontend. Open **Investigation progress** to see model confirmation, clarification or a recorded rule-based fallback after timeout or invalid output. Unset `OPSPILOT_INTENT_MODE` or use `fixture` for the default. Stop the model server with Ctrl-C. [Structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

```sh
OPSPILOT_INTENT_MODE=ollama OPSPILOT_OLLAMA_CPU=1 \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

## Semantic policy search

Cache the pinned BGE-small `onnx/model.onnx` and `tokenizer.json` as `model.onnx` and `tokenizer.json` directly inside `.opspilot-runtime/bge-small-en-v1.5/`. Alternatively, export `OPSPILOT_BGE_DIR` with the directory containing both files in every shell that runs the API, publisher or tests. The loader verifies both SHA-256 hashes. It uses ONNX Runtime on CPU with local tokenization and 384-dimensional normalized vectors. [Pinned model revision](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a) · [Artifact names and expected hashes](../apps/api/src/opspilot/policy_embeddings.py)

```sh
uv sync --locked --extra embeddings
OPSPILOT_POLICY_MODE=semantic \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

Keep the normal frontend running. Try “What rule explains when an overloaded parcel sorting shift needs to tell the manager?” A semantic match names the method alongside the citation. Exact phrase matches remain available. If you also use PostgreSQL, include both `--extra embeddings` and `--extra postgres` in the same sync.

## PostgreSQL delivery reader

Use a local Docker daemon with the Compose plugin. On macOS, one option is the dedicated Colima profile below. Its first start may need network access for the VM image. Exporting the Docker context selects the profile for commands in that shell.

```sh
colima start opspilot-dev --vm-type vz --cpus 4 --memory 4 --runtime docker --activate=false
export DOCKER_CONTEXT=colima-opspilot-dev
docker version --format '{{.Server.Version}}'
```

With another local daemon, use its local context. The base Compose project binds PostgreSQL to `127.0.0.1:55432`. Run the following in a shell using that context. Bootstrap creates local password files and seeds the same synthetic delivery rows on repeated runs. [Compose configuration](../compose.yaml) · [Colima profiles](https://www.colima.run/docs/profiles/)

```sh
uv sync --locked --extra postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres --prepare-secrets
docker compose up -d --wait postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres
```

Replace the API launch command and start the normal frontend.

```sh
OPSPILOT_DB_BACKEND=postgres \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

The API selects a read-only shipment login for each analyst. The reporting view restricts the login to its assigned organization and hubs. Database failure is visible to the caller. Capacity reads and the application journal still use SQLite.

Keep the generated credentials in the ignored `.opspilot-secrets/` directory with the matching data volume. `OPSPILOT_PG_PORT` and `OPSPILOT_PG_SECRET_DIR` override the port and password directory. Use the same settings for Compose, Python, tests and the API. To stop PostgreSQL and retain the volume, run `docker compose stop postgres` in the same context. To stop the dedicated VM, use `colima stop opspilot-dev` after its services are finished.

## pgvector policy search

Start with a running local Docker daemon and the cached files from [semantic policy search](#semantic-policy-search). Use one shell for the following steps, with the same local Docker context throughout. This profile has its own port, Compose project, password directory and data volume.

```sh
export OPSPILOT_PG_PORT=55433
export OPSPILOT_PG_SECRET_DIR="$PWD/.opspilot-secrets/pgvector"
uv sync --locked --extra embeddings --extra postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres --prepare-secrets
docker compose --project-name opspilot-vectors -f compose.yaml -f compose.pgvector.yaml up -d --wait postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.postgres_policies
```

In the same shell, start the API with both optional readers. Start the normal frontend in another terminal. Any separate shell running the API or database checks needs the same exported database and model settings. The publisher stores vectors for the authorized readers to query. Rerun publication and restart the API after changing the bundled corpus. A stale publication reports an unavailable reader. [Vector schema](../apps/api/src/opspilot/data/002_policy_vectors.sql) · [pgvector image tags](https://github.com/pgvector/pgvector#docker)

```sh
OPSPILOT_DB_BACKEND=postgres OPSPILOT_POLICY_MODE=pgvector \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

Stop the service and retain its vectors using the same context and Compose files.

```sh
docker compose --project-name opspilot-vectors -f compose.yaml -f compose.pgvector.yaml stop postgres
```

## Verify locally

After installing the locked dependencies, run either the default release verifier or the cached-model variant. The second also requires the embeddings extra and pinned files. Both use the in-process API, synthetic fixtures and disposable journals. They check the Python suite, offline lockfile, frontend production build, delivery baseline and workflow graders. The cached variant also evaluates policy retrieval in three datasets. The script disables live database tests.

```sh
sh scripts/verify-local.sh
sh scripts/verify-local.sh --cached-model
```

To enforce a process-wide network denial for the verifier on macOS where `sandbox-exec` is available, use the following invocation. Browser and Ollama checks need loopback listeners and run separately. The original process-wide offline result was user-reported. [Release evidence](../PLANS.md#fixture-release-and-desktop-verification)

```sh
/usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)' sh scripts/verify-local.sh --cached-model
```

### Individual checks

```sh
.venv/bin/python -m pytest
npm --prefix apps/web run build
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_delivery
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_workflows
```

The delivery grader compares eight cases on the direct function and graph, including read counts. The workflow grader uses the local MCP tool over stdio. Both report failed fields by case and exit nonzero on a failed check. To repeat with cached CPU embeddings, run the following checks.

```sh
OPSPILOT_TEST_EMBEDDINGS=1 .venv/bin/python -m pytest -q tests/test_policies.py
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_workflows --policy-mode semantic
```

### Policy retrieval benchmarks

Compare the default and optional policy readers on the same questions. The default pilot has 24 questions. `--expanded` includes those 24 plus 12 development cases. `--holdout` replays the original 16-question holdout, now a regression set. `--fresh-holdout` uses the separate 16-question clause-selection holdout. The grader reports expected citations, correct abstentions and mismatches by ID. Model-backed modes also measure whether the expected clause ranked in the top five.

```sh
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode fixture --fresh-holdout
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode semantic --fresh-holdout
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode semantic --expanded
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode semantic --holdout
```

### Live database checks

Run these only against a bootstrapped local demo database. The integration tests exercise seeding, publication and database privileges. For the base PostgreSQL reader, use its settings and run the first command. For the pgvector project, use its port and secret directory with the cached BGE model, and run the remaining commands.

```sh
OPSPILOT_TEST_POSTGRES=1 uv run --no-sync pytest -m postgres
OPSPILOT_TEST_POSTGRES=1 OPSPILOT_TEST_PGVECTOR=1 uv run --no-sync pytest -m postgres
OPSPILOT_TEST_POSTGRES=1 OPSPILOT_TEST_PGVECTOR=1 OPSPILOT_TEST_EMBEDDINGS=1 uv run --no-sync pytest
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode pgvector --expanded
```

For parity with the other policy readers, repeat the last command with `--holdout` and `--fresh-holdout` in place of `--expanded`.

### Browser regression

With the standard dependencies and Google Chrome installed, run the existing Playwright test from the repository root.

```sh
npm --prefix apps/web run test:e2e
```

Playwright starts a fixture API on `127.0.0.1:18000` and Vite on `127.0.0.1:15173`. Leave both ports available. It uses a disposable journal and Chrome profile, checks counts and SQL, reopens the run after reload, downloads both reports and verifies that a restricted request stops before SQL. The environment must permit loopback binding and Chrome startup. If a restricted runner blocks Chrome registration, use a normal local terminal. [Browser test](../apps/web/tests/delivery.spec.ts)

### Local workflow timings

Replace the API launch command with the following, then submit an investigation or approve a simulated purchase.

```sh
OPSPILOT_METRICS_FILE=.opspilot-state/workflow-metrics.jsonl \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

Each JSON line records a run or proposal ID, outcome, active processing time and stage offsets. Validated Ollama replies add a model name and input/output token counts. Purchase timings exclude the human wait. The owner-only file omits questions, SQL, policy excerpts and purchase details. If the file is unavailable, the worker logs a generic warning and continues. [Instrumentation details](EVALUATION_STRATEGY.md#local-instrumentation)
