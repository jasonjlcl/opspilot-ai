# OpsPilot AI

A local operations analysis workspace for Harbor Finch Logistics, a fictional company. Investigate delivery and warehouse capacity, look up dated policy clauses, and review simulated purchases from a React workspace with saved evidence.

## Run on your Mac

Prerequisites are Python 3.13, uv, and Node 26 with npm. Install dependencies once from the lockfiles:

```sh
uv sync --locked
npm --prefix apps/web ci
```

Start the backend and frontend in separate terminals from this directory:

```sh
uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

```sh
npm --prefix apps/web run dev
```

Open [the local workspace](http://127.0.0.1:5173). Run the prefilled investigation. Verify **930 / 1,000** for November and **860 / 1,000** for December, **−7.0 percentage points**, and **60 of 70** additional late deliveries attributed to East Hub. Open **View executed SQL** to inspect the query and compare those results with the table. Switch to the East-only identity to see that the same question uses East counts. Try asking about North from that identity to see the denial, or ask “Why did it drop?” for a clarification.

From a completed delivery comparison, use **Download CSV** for the monthly totals or **Download printable report** for the same totals, authorized scope, SQL, and any still-accessible policy citation. Open the downloaded HTML file in a browser to print it.

The request path is **React → saved run → local LangGraph worker → request validation → bound SQL → counts, chart and evidence**. The demo identity selector is for synthetic fixture testing on loopback. The default shipment reader uses SQLite in memory, so the demo starts without a database daemon or AI model. The direct analysis endpoint remains the baseline for comparison. External tracing is disabled for investigations.

### Opt in to on-device intent checking

Start the cached Ollama server using the CPU command under [Verify locally](#verify-locally). Then use the normal frontend command and start the backend with:

```sh
OPSPILOT_INTENT_MODE=ollama OPSPILOT_OLLAMA_CPU=1 \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

OpsPilot first checks the demo identity, dates, and hub scope. The local model can confirm the comparison or ask for clarification. Code supplies the SQL parameters and computes the results. If the model is unavailable or returns malformed output, the run uses the validated rule-based plan and records that fallback in **Investigation progress**. Set `OPSPILOT_INTENT_MODE=fixture` or omit the setting for the default mode.

The API saves progress and results in a private SQLite file at `.opspilot-state/runs.sqlite3`. Open **Investigation progress** to see the steps that ran, including scope and date validation, query completion, and analysis. The browser resumes after the last received event if the connection drops. Reload the workspace and open **Recent investigations** to recover the saved steps and result. Set `OPSPILOT_RUN_DB` to use a separate private local file for testing. Run questions and results are saved locally, so use synthetic inputs in this workspace.

### Try a simulated purchase approval

1. Choose **Analyst · East only** and open **Purchases**. Submit a fictional East Hub proposal for **Anchor Cartons**, **SGD 2,500**, with quote **Q-DEMO-001**.
2. Switch to **Manager · East only**. Open the policy and review history, then choose **Approve simulation**. The manager can also reject a pending proposal with a reason.
3. Switch back to the East-only analyst or reload and select that identity again. The saved proposal shows a single simulation receipt and its review history.

The demo review expires after 24 hours. Every proposal requires an eligible review. For amounts of SGD 2,000 or more, the missing-quote response cites PROC-001 v1 §3.2. LangGraph resumes from the saved review and invokes the built-in simulator over MCP stdio. The simulator checks the saved approval again and records the receipt and audit entry in the local SQLite journal. The standard `uv sync --locked` setup includes the MCP SDK. [Official MCP Python SDK](https://pypi.org/project/mcp/1.30.0/)

### Try local policy retrieval

Choose **Look up meal policy** to see the SGD 120 cap in EXP-001 v2 §2.1. Ask “Does a SGD 130 domestic meal comply on Dec 10, 2025?” to compare the amount against the cited cap. Ask “What was the cap for a domestic meal on Nov 10, 2025?” to find the SGD 100 cap in v1. Use a full date for historical questions. Undated searches use the fixed demo date.

Choose **Check East Hub sort capacity** to see the 15 December fixture reading of **120 against 100** and the applicable **110%** warehouse escalation clause. Capacity data comes from one dated observation in the local SQLite fixture. **Compare delivery and check policy** presents the delivery trend and the escalation clause together. Policy-only and combined answers are saved in **Recent investigations**.

The default uses local phrase matching over 17 synthetic Markdown revisions and 27 citable sections. Ask “Show INV-001 section 2.1” for the current demo inventory recount threshold, or add “as of 2025-12-14” to see the earlier rule. Document grants and effective dates are checked before matching. The citation endpoint and reopened runs recheck access to the cited revision. [Policy design](docs/RAG_DESIGN.md#current-implementation)

#### Opt in to semantic policy search

After caching the pinned BGE-small artifacts in `.opspilot-runtime/bge-small-en-v1.5`, install the optional dependencies with `uv sync --locked --extra embeddings`. Add `--extra postgres` if you use the PostgreSQL delivery reader. Start the backend from the project root and use the normal frontend command:

```sh
OPSPILOT_POLICY_MODE=semantic uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

Try “What rule explains when an overloaded parcel sorting shift needs to tell the manager?” The cited clause identifies that it was matched by local semantic search. The model runs in-process on the CPU. `OPSPILOT_BGE_DIR` can point to another directory containing the same verified artifacts. [Pinned model files](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a)

Run the cached-model regression with `OPSPILOT_TEST_EMBEDDINGS=1 .venv/bin/python -m pytest -q tests/test_policies.py`.

#### Store policy vectors in local PostgreSQL

The optional pgvector Compose override uses a separate project, port, password directory, and data volume. In the project directory, with Colima running and the cached embedding model available:

```sh
export OPSPILOT_PG_PORT=55433
export OPSPILOT_PG_SECRET_DIR="$PWD/.opspilot-secrets/pgvector"
uv sync --locked --extra embeddings --extra postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres --prepare-secrets
docker --context colima-opspilot-dev compose --project-name opspilot-vectors \
  -f compose.yaml -f compose.pgvector.yaml up -d --wait postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.postgres_policies
```

Start the normal frontend, then start the API with both readers enabled:

```sh
OPSPILOT_DB_BACKEND=postgres OPSPILOT_POLICY_MODE=pgvector \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

From a terminal with the same database settings, run the live tests and evaluate the pilot:

```sh
OPSPILOT_TEST_POSTGRES=1 OPSPILOT_TEST_PGVECTOR=1 uv run --no-sync pytest -m postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode pgvector --expanded
```

Use `--mode fixture` or `--mode semantic` to evaluate without the database. The `--expanded` option runs all 36 questions, including the original 24-question pilot. After changing the bundled policy corpus, rerun vector publication and restart the API. The vector reader reports a stale publication as unavailable. To stop the service and keep the vectors, use the same Compose options with `stop postgres`. [pgvector image tags](https://github.com/pgvector/pgvector#docker)

For the separate 16-question holdout, run:

```sh
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_policies --mode semantic --fresh-holdout
```

Use `--holdout` to replay the original holdout, which is now a regression set. The report shows how often the expected clause appeared among the five authorized semantic candidates and how often the final citation was correct. The final answer still shows at most one clause.

## Use local PostgreSQL

Colima, the Docker CLI, and the Compose plugin are already installed on this Mac. Start the OpsPilot profile from a normal macOS Terminal. The first start needs internet access to download the VM image. The profile uses 4 CPU cores and 4 GiB RAM.

```sh
colima start opspilot-dev --vm-type vz --cpus 4 --memory 4 --runtime docker --activate=false
docker --context colima-opspilot-dev version --format '{{.Server.Version}}'
```

A Docker server version confirms the daemon is ready. In the restricted Codex command session, Lima's macOS boot-status check was denied before the VM could start. The commands above use a dedicated context and leave your current Docker context selected. [Colima profiles](https://www.colima.run/docs/profiles/) · [Colima startup flags](https://www.colima.run/docs/commands/)

The project's Compose file binds PostgreSQL to `127.0.0.1:55432` and keeps data in its own named volume. From this project directory:

```sh
uv sync --locked --extra postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres --prepare-secrets
docker --context colima-opspilot-dev compose up -d --wait postgres
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.bootstrap_postgres
```

Start the backend in PostgreSQL mode and run the same Vite command shown above:

```sh
OPSPILOT_DB_BACKEND=postgres uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

Bootstrap creates its own schema and seeds the same fixtures on every run. The password files are generated locally under `.opspilot-secrets/`, which is ignored by Git. Keep them with the matching database volume. `OPSPILOT_PG_PORT` and `OPSPILOT_PG_SECRET_DIR` can override the local port and file location. Set both Compose and Python to the same values when overriding them.

Each demo actor connects with a distinct read-only PostgreSQL login. The view checks the login as well as the organization, so the East-only login can see only East rows even if application filters are absent. The API uses only the reader logins. If PostgreSQL is unavailable, PostgreSQL mode reports a failed run. Stop the database with `docker --context colima-opspilot-dev compose stop postgres` to retain its volume, or use `colima stop opspilot-dev` to stop the VM as well.

## Verify locally

Run the release checks with dependencies already installed. The cached-model option adds the local BGE-small workflow and retrieval benchmarks.

```sh
sh scripts/verify-local.sh
sh scripts/verify-local.sh --cached-model
```

The script runs the fixture tests, the offline lockfile check, the cached frontend build, and the workflow graders. It uses disposable data and in-process API calls. To deny network access for the verifier and its child processes, run this from macOS Terminal:

```sh
/usr/bin/sandbox-exec -p '(version 1) (allow default) (deny network*)' sh scripts/verify-local.sh --cached-model
```

The browser and Ollama checks below require loopback listeners and run separately.

```sh
.venv/bin/python -m pytest
npm --prefix apps/web run build
```

Run the first delivery evaluation to compare the direct function and the LangGraph workflow on the same eight fixture cases:

```sh
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.evaluate_delivery
```

It checks fixed delivery counts, scope, clarification, missing data, and the number of SQL reads. The report includes fixture timings and lists failed checks by case ID.

Run the policy and simulated purchase workflow evaluation with fixtures, then repeat with the cached BGE-small model:

```sh
PYTHONPATH=apps/api/src .venv/bin/python -m opspilot.evaluate_workflows
PYTHONPATH=apps/api/src .venv/bin/python -m opspilot.evaluate_workflows --policy-mode semantic
```

The evaluator uses the FastAPI application in-process, a disposable SQLite journal, and the local MCP tool over stdio. It exercises policy revision selection, abstention, saved evidence, and simulated approvals without a listening API or database service. The semantic run requires the existing cached BGE-small files. Both commands exit with a nonzero status on a failed check.

<a id="opt-in-to-local-delivery-timings"></a>

### Opt in to local workflow timings

Start the backend with a local metrics file, then submit an investigation or approve a simulated purchase in the workspace.

```sh
OPSPILOT_METRICS_FILE=.opspilot-state/workflow-metrics.jsonl \
  uv run --no-sync uvicorn opspilot.api:app --app-dir apps/api/src --host 127.0.0.1 --port 8000
```

The workers append JSON lines with the run or proposal ID, outcome, active processing time, and stage offsets. Saved investigations include policy lookup timings and, after a validated Ollama reply, the model name and input and output token counts. Simulated purchase records cover each worker attempt after approval or when an overdue proposal is processed. The elapsed time excludes the wait for a person to review. The file stays on your Mac with owner-only permissions and excludes question text, SQL, excerpts, and purchase details. If the file is unavailable, workflow processing continues and the backend logs a generic warning.

### Browser regression

From the project directory in macOS Terminal, run the browser check with Google Chrome installed:

```sh
npm --prefix apps/web run test:e2e
```

Playwright starts the fixture API on `127.0.0.1:18000` and Vite on `127.0.0.1:15173`. It creates a disposable history file, checks the chart and counts against the reference case, opens the SQL evidence, reloads the saved run, downloads both report formats, and verifies a restricted request stops before SQL. It uses the installed Chrome with a temporary profile. Run it from macOS Terminal if the command runner denies loopback binding or Chrome app registration.

### PostgreSQL and model checks

After bootstrapping PostgreSQL, run its opt-in integration tests:

```sh
OPSPILOT_TEST_POSTGRES=1 uv run --no-sync pytest -m postgres
```

To reproduce the CPU smoke check with the workspace-local Ollama 0.40.19 and cached Qwen3 4B, start the server from this directory:

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_MODELS="$PWD/.opspilot-runtime/models" LLAMA_ARG_DEVICE=none \
  .opspilot-runtime/ollama-v0.40.19/ollama serve
```

Run the smoke check from a second terminal:

```sh
PYTHONPATH=apps/api/src uv run --no-sync python -m opspilot.ollama_smoke --cpu
```

The check classifies the fixed synthetic question, validates the returned JSON, and reports token counts and timings. It connects directly to `127.0.0.1`. Use `--port` for a different local Ollama port. The recorded CPU results are in [PLANS.md](PLANS.md#on-device-model-evidence). Stop the server with Ctrl-C in the first terminal. [Ollama local mode](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) · [Structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

To inspect the canonical result with no third-party Python dependencies or listening ports:

```sh
PYTHONPATH=apps/api/src python3 -B -m opspilot
```

[Delivery plan](PLANS.md) · [API examples](docs/API_EXAMPLES.md) · [Demo and case study](docs/PORTFOLIO_CASE_STUDY.md) · [Product acceptance criteria](docs/PRODUCT_REQUIREMENTS.md#verify-the-first-workflow) · [Dataset reference](docs/DATABASE_DESIGN.md#ground-truth-contracts)
