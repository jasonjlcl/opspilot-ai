# Reliability drills in the Ubuntu lab

An OpsPilot investigation can take longer to recover than its API. In the Phase 6 lab, systemd restarted the API, the saved worker lease expired, and the same investigation finished. The client resumed its progress stream using the last event ID it received. This guide records the timings and shows what to check during a similar incident.

## Objectives for the lab

A service-level indicator (SLI) measures behavior a user cares about. A service-level objective (SLO) sets a target for that measure. An error budget counts how many observations may fall short during the agreed window. The following are proposed objectives for scheduled, synthetic demo sessions. The drills below provide spot checks. [Google SRE Workbook on implementing SLOs](https://sre.google/workbook/implementing-slos/)

| User outcome | Indicator and measurement | Proposed lab objective |
| --- | --- | --- |
| Start a delivery investigation | Successful, correctly scoped PostgreSQL-backed delivery probes divided by scheduled probes. Send one request per minute through the demo proxy with a 2-second deadline. Count an incorrect result, non-200 response, timeout, or missed probe as bad. | 99% during declared demo windows. The 1% budget allows 6 bad samples per 600 scheduled probes, equivalent to 10 demo hours. |
| See a prompt response | Successful responses to the same delivery probe in less than 500 ms divided by scheduled probes. Time from request start through response body receipt. Count errors and missed probes as slow. Track p95 alongside it. | 95% within 500 ms, allowing 30 bad samples per 600. Investigation completion and event-stream duration have separate timings. |
| Resume an interrupted investigation | Elapsed time from forced API termination to a completed result for the same run. Record API liveness recovery independently. | Recover both API liveness and the interrupted run within 60 seconds in a planned drill. |
| Recover from a local backup | Elapsed time from starting the restore verifier to a usable copy with checksums, data and scope validated. Compare the incident timestamp with each snapshot timestamp to estimate the recovery point. | Verify a synthetic restore within 5 minutes once the backup is available. Backups are on demand, so the age of recoverable data depends on the last valid backup. |

Establish the affected user workflow before resetting anything. A successful `/api/v1/health` means the API is answering. A scoped delivery query checks that the API can also read the data a demo user needs. An HTTP 202 on submission or a 200 when reading a queued run confirms the API responded. The user still needs the run to reach `completed`.

## Recorded drills

**7 December 2026.** The rehearsal used a single Ubuntu ARM64 guest with a disposable FastAPI unit, an isolated SQLite journal, the existing disposable PostgreSQL restore cluster, and a separate Prometheus process. All drill listeners were guest loopback only. An HTTP test double exercised Ollama failure handling. The latency sample used 30 sequential direct API calls against one synthetic East Hub query, with one prior warm-up. The planned proxy measurement and an availability window remain unmeasured.

| Scenario | Observed detection and recovery | Outcome |
| --- | --- | --- |
| Healthy delivery baseline | p95 **12 ms**, maximum **13 ms** | **30/30** responses matched the reference and arrived within 500 ms. |
| FastAPI killed mid-investigation | Browser-style SSE connection closed after **0.018 s** and the isolated scrape went down after **0.248 s**. API health returned in **3.45 s** and the same investigation completed in **30.05 s**. | systemd started a new PID. The durable job ran twice under one run ID. SSE replay returned 12 unique, contiguous event IDs across both connections, including one restart and one terminal event. The model-checking stage ran again on the second attempt. |
| Simulated receipt before and after API restart | East Analyst review received HTTP 403. East Manager approval produced a receipt. An identical review replay returned HTTP 200. | Retrying the proposal and review returned the saved outcome. The journal contained **1** effect row with the original receipt. |
| PostgreSQL stopped | The delivery request returned HTTP 503 in **0.21 s** and a scrape showed the scoped probe down in **0.21 s**. A new query succeeded **2.30 s** after the start command. | API health remained 200 and the previous receipt was readable. The run submitted during the outage reached terminal `database_unavailable`. A new query worked after restart. |
| Ollama unreachable or invalid reply | Deterministic results arrived **0.23 s** after submission with no listener and **0.28 s** with a malformed HTTP 200 reply. | Both runs recorded `delivery.model_fallback` and matched the direct delivery result. |
| Client and model timeouts | The client read timed out after **0.38 s** during a stalled SSE stream. A deterministic result arrived in **20.27 s** after submission when the model request timed out. | The same idempotency key reopened the run. Reconnecting from the last event ID replayed 5 later events through completion. |
| Prometheus stopped | The direct probe observed the collector outage in **0.024 s**. Readiness and a new successful scrape were observed **0.10 s** after restarting. | The isolated delivery query and saved receipt remained available during the monitoring gap. |
| Backup and restore | New snapshots took **0.15 s**. Verification and a disposable restore took **1.17 s**. | Checksums passed. The restored database had shipments, policy vectors and the expected East Hub restrictions. The SQLite backup contained the completed run and one receipt, and its restored copy matched. |

The unavailability timings start from the control action or request submission and end at the first observed check. The harness polled at about 100 ms and the isolated collector scraped every second. The regular lab uses 30-second scrapes. A failed scrape can appear before an alert fires. An offline rule test covered six assertions for two existing rules: alerts had not fired before the hold time elapsed, sustained failures fired after 2 minutes for a scrape target and 1 minute for PostgreSQL, and both cleared after recovery. These checks exercised rule evaluation. The lab has no external alert delivery. [Alert rule tests](../deploy/linux/monitoring/tests/reliability-alerts.yml) · [Prometheus rule testing](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/)

## Incident runbook

Work in a disposable guest or use dedicated lab listeners, an independent journal and a confirmed disposable restore cluster. Check the effective systemd unit, its working directory, state paths and listeners before injecting a failure. Never attach a drill to the regular service, database or journal. Record the fault timestamp, first signal, first healthy request, first successful workflow, and integrity checks.

| Symptom | Diagnosis and recovery | Prevention or follow-up |
| --- | --- | --- |
| Event stream closes and API target goes down | Check the drill unit in journald and compare the PID before and after. When the API answers again, query the saved run. Reconnect using its last received `Last-Event-ID`. If a submission's response was lost, retry the identical request with its original `Idempotency-Key`. Confirm a single terminal event and stable run ID. | Keep process and workflow recovery separate in the incident timeline. Allow for the 30-second worker lease. A retry can repeat progress stages with new event IDs. |
| The health route is green while delivery is failing | Check `opspilot_postgres_up` and a scoped delivery probe. Inspect the disposable cluster status. After it starts, rerun the probe and start a fresh investigation if the earlier one reached terminal `database_unavailable`. | Include a scoped read in readiness checks. Verify that retries preserve access scope. |
| Optional model stalls or emits an invalid reply | Look for `delivery.model_fallback` in progress events. Retry the same submission key and resume the stream if the client disconnected. Compare data evidence against the deterministic baseline and check whether the model endpoint is listening or returning valid structured output. | Track the fallback rate and duration separately. The default demo uses deterministic execution and the model socket can wait up to 20 seconds during an optional Ollama run. |
| Grafana panels stop updating or Prometheus stops serving | Check Prometheus readiness and recent sample timestamps. Run a direct scoped workflow probe so you can tell whether observation failed or the application failed. When the collector returns, verify fresh target samples. | A collector cannot report its own outage while it is down. An independent watcher or an external notification path would extend coverage. |
| A restore is needed | Use the checksum and restore verifier on a disposable PostgreSQL instance with a private Unix socket. Verify fixture data, East Hub reader scope and the SQLite journal before using a copy. Compare snapshot timestamps against the first known data loss. | A copy kept on the same VM covers logical restore practice. Document independent storage and snapshot cadence before setting a data-loss objective. [Backup and restore procedure](LINUX_OPERATIONS.md#try-the-backup-and-restore-check) |

## Rehearse the failure

1. Establish a scoped delivery baseline and save one manager-approved synthetic receipt in the disposable journal. Record the API PID. Point the disposable Prometheus instance at the disposable API and check that both the scrape target and scoped reader are healthy.
2. Submit a delivery investigation in the disposable API with optional model mode enabled. Use a loopback test double to hold a model response so the investigation stays in progress. Record the last event ID, then terminate the confirmed disposable API unit's main process. Time the return of the health route and the original run separately. Resume the stream and compare event IDs and the receipt before and after.
3. Stop only the disposable PostgreSQL cluster and check the direct query and queued workflow while it is down. Start the cluster again and confirm a new scoped query succeeds. In a separate exercise, stop the disposable collector and confirm the API still serves the same query and receipt. Restart the collector and compare the first healthy sample's timestamp with the restart time.
4. Take a dump and an online journal copy from the disposable inputs. Verify the checksum manifest and restore to a separate private destination. Compare the recovered journal against the backup and check the PostgreSQL reader's East Hub scope. Remove drill processes, listeners and temporary state after collecting evidence.

Start with these checks for the relevant **disposable** API unit, setting `DRILL_UNIT` to its exact name. The rule fixture uses synthetic Prometheus time series and can run without a live collector.

```sh
systemctl show "$DRILL_UNIT" -p MainPID -p ActiveState -p NRestarts
journalctl -u "$DRILL_UNIT" -n 40 --no-pager
pg_lsclusters
promtool test rules deploy/linux/monitoring/tests/reliability-alerts.yml
```

When practising incident investigation, write one sentence about user impact, then name the layer that stopped working and the evidence for it. For the PostgreSQL drill, the API process and previously saved simulated receipt were available. New delivery queries failed because their scoped database dependency was offline. Recovery needed a successful scoped read and a new investigation.

## Evidence limits

This is a single-host fixture lab with a single worker, a local journal, and simulated purchase effects. Application restart recovery was exercised with the original journal and a new process. Whole-VM loss, repeated fault injection under load, and externally delivered alerts are outside this exercise. The isolated restore checks cover two separate snapshots and do not establish cross-store point-in-time consistency. The optional model test double establishes timeout, validation and fallback behavior. The separate [evaluation strategy](EVALUATION_STRATEGY.md) covers model and workflow quality.
