# Ask OpsPilot about the Ubuntu lab

The optional AIOps API lets a local infrastructure administrator ask questions about the lab and save the evidence. For example, “Is PostgreSQL available?” checks whether the application's scoped reader could connect and query. “What happened before the most recent service restart?” can show a process start and preceding metrics if they were collected.

## How an investigation runs

1. FastAPI checks its loopback and Origin rules, then verifies a separate administrator bearer token. Business fixture identities, including a header claiming to be an admin, cannot grant access to these endpoints.
2. A new branch of the existing LangGraph classifies the question into one of ten supported topics. The branch picks fixed read-only diagnostics for that topic. It asks for clarification when it does not recognize the wording.
3. The diagnostics query the private loopback Prometheus or the existing SQLite workflow journal. Prometheus requests have bounded lookbacks, a query timeout and a response size cap. The collector must have scraped the relevant job within 90 seconds, and the target must be up for its numeric metrics to be used. The journal reader returns up to five approved failure codes from runs created within 30 minutes. It returns no original business questions, records, or raw logs.
4. Deterministic templates produce a summary with cited **observations**, explicit **correlations** when relevant, and **confirmed causes** only for a failure category explicitly recorded by the workflow. Each citation includes its source, fixed metric expression or field, time, value and unit. A metric timestamp is its query evaluation time. A workflow timestamp marks when the run was created.
5. The API saves the evidence and diagnosis in a separate table in the private journal. It retains up to 100 investigations and returns the 10 most recent in history. It omits the raw question and token. The same administrator credential is required to reopen a result after restart.

## Ask a question

| Example | Evidence and limits |
| --- | --- |
| Is the Linux server healthy? | API and Node Exporter scrapes, the scoped database probe, host CPU and RAM, and root disk use. |
| Why has API latency increased? | Estimated p95 for the direct delivery endpoint in two adjacent five-minute windows. Each window needs about 10 or more requests based on Prometheus counter increases. Concurrent HTTP 5xx responses are possible context. |
| Which service is consuming the most CPU? | CPU rates for the instrumented OpsPilot process and Node Exporter, with the host rate for context. Services outside those two cannot be ranked. |
| Is memory pressure affecting application performance? | Current available RAM and delivery p95 when sampled. One pair of readings cannot confirm a relationship or diagnose memory pressure. |
| Is PostgreSQL available? | The result of the OpsPilot scoped connection-and-query probe. Requires a PostgreSQL-backed monitoring profile. |
| Why did an investigation fail? | The latest eligible failure code among recently created runs. It can confirm the recorded scope denial or dependency failure and leaves deeper causes open. |
| Summarize recent application errors. | Estimated HTTP 5xx tally when Prometheus has a series and up to five approved workflow failures. |
| Has LLM inference become slower? | Estimated p95 for the model-check stage over two five-minute windows, including fallbacks. Sparse or disabled inference yields missing evidence. |
| Is disk usage approaching its configured threshold? | Root disk usage compared with the lab alert threshold of 85%. |
| What happened before the most recent service restart? | API process start time, changes sampled over 30 minutes, and available scrape status and HTTP error metrics before a recent start. It does not read systemd logs or infer the cause of a restart. |

## Enable in a private API process

AIOps is disabled unless `OPSPILOT_AIOPS_TOKEN_FILE` points to a valid private file owned by the API's effective user. Use a dedicated process or a reviewed private release and keep the token out of the repository. The following example uses the repo's existing dependencies, a separate state directory, and an available loopback port. Keep open the shell running the service.

```sh
umask 077
p7_state=$(mktemp -d)
.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))' > "$p7_state/admin.token"
OPSPILOT_AIOPS_TOKEN_FILE="$p7_state/admin.token" \
OPSPILOT_RUN_DB="$p7_state/runs.sqlite3" \
.venv/bin/python -m uvicorn opspilot.api:app --app-dir apps/api/src \
  --host 127.0.0.1 --port 18081 --no-access-log --no-proxy-headers
```

The collector defaults to `127.0.0.1:9090`. Set `OPSPILOT_AIOPS_PROMETHEUS_PORT` to use a different local collector. If no collector is reachable, metrics-based diagnoses report missing evidence. To emit the app's own private runtime metrics, use the existing monitoring dependency and profile. The diagnostics do not require an external account or local model. [Ubuntu monitoring guide](LINUX_MONITORING.md)

From another trusted shell, set `OPSPILOT_AIOPS_TOKEN_FILE` to the same token file path. This example reads the token without putting its value in the URL, shell history, or process arguments. It asks a question and reopens the saved result.

```sh
python3 - <<'PY'
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

base = "http://127.0.0.1:18081/api/v1/infrastructure/investigations"
token = Path(os.environ["OPSPILOT_AIOPS_TOKEN_FILE"]).read_text().strip()
headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
data = json.dumps({"question": "Is PostgreSQL available?"}).encode()
with urlopen(Request(base, data=data, headers=headers), timeout=15) as response:
    result = json.load(response)
with urlopen(Request(base + "/" + result["investigation_id"], headers=headers), timeout=5) as response:
    print(json.dumps(json.load(response), indent=2))
PY
```

The API supports two concurrent diagnostic requests. A 429 means both slots are busy. A 503 means the journal could not be read or written. The shared token is a private lab credential. It authenticates access at the API boundary and does not identify individual people, expire on its own, or provide production identity management. Rotate it by replacing the file and restarting the private API process.

## Verified in the lab

On 7 December 2026, the ten example questions selected their intended diagnostic paths. An isolated Ubuntu API read live PostgreSQL and host evidence from the existing collector. A separate collector observed the isolated API process restart and measured its CPU. The API cited a real scope-denial code from a synthetic workflow while omitting the original business question. Under light traffic, it reported partial or insufficient evidence for several questions, including latency and model comparisons. After 25 synthetic delivery requests, the current p95 became available while the preceding window still lacked enough samples. History reopened after process restart, and a browser without the credential was denied.

This milestone delivers the API and fixed read adapters. The dedicated infrastructure MCP server and React System Health workspace are later phases. Infrastructure actions and raw log access are outside this diagnostic workflow. The existing deployed lab still uses the previous release. The local Python suite passed 77 tests with 14 optional database or cached-model checks skipped. [Milestone record](../PLANS.md#linux-lab-phase-7)
