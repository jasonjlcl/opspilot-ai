# Monitoring the Ubuntu lab

Phase 5 adds Prometheus, Node Exporter, Grafana OSS, and optional FastAPI metrics. Installations use native Ubuntu ARM64 packages and systemd, consistent with the rest of the lab. Node Exporter measures the guest OS directly, and the setup shares the existing VM and its package and service tooling. A container stack would add an engine and a second networking layer. The deployed versions were Prometheus 2.45.3, Node Exporter 1.7.0, and Grafana OSS 13.3.2. [Grafana Ubuntu installation](https://grafana.com/docs/grafana/latest/setup-grafana/installation/debian/) · [Node Exporter guide](https://prometheus.io/docs/guides/node-exporter/)

[Open the lab dashboards through the Mac tunnel](http://127.0.0.1:3000/dashboards)

![The live Ubuntu Grafana dashboard with CPU usage, load average, memory used, available RAM, and swap](screenshots/ubuntu-monitoring.jpg)

| Dashboard | What you can check |
| --- | --- |
| Linux infrastructure | CPU, load, available RAM, swap, disk usage and I/O, network throughput, and uptime |
| OpsPilot application health | Scrape status, request counts and rates by response class, and p95 request latency excluding event streams |
| AI and workflow performance | Active jobs, outcomes and durations, retrieval and simulator timings, model timing and tokens when enabled, and fallback counts |
| PostgreSQL health | A scoped reader's query status and latency for shipment and policy database calls |
| Reliability and errors | Target status, server error percentage, failed investigations, and firing local alert rules |

Metrics are numbers sampled every 30 seconds. Node Exporter exposes OS counters and gauges. The app uses counters for finished requests and outcomes, a gauge for work in progress, and histograms for duration. PromQL calculates a rate over a time window or estimates p95 from histogram buckets. A p95 point from a few test requests should be read as a lab sample. For individual service failures, look in journald. Distributed traces can later connect work across processes.

Prometheus retains up to three days with a 256 MB size limit for stored blocks. It evaluates four local rules for failed scrapes, a failed scoped database check, root disk use above 85%, and elevated 5xx responses with a minimum sample. These are practice thresholds. The rules show state locally and have no external notification destination. [Prometheus storage and retention](https://prometheus.io/docs/prometheus/latest/storage/)

## Access and privacy

The guest binds Grafana to `127.0.0.1:3000`, Prometheus to `127.0.0.1:9090`, and Node Exporter to `127.0.0.1:9100`. The named SSH account can forward Grafana and the existing app proxy. Grafana is a Viewer session for anyone who can establish that private forward. The provisioning files control dashboards, and this lab setup has no browser administrator login.

Prometheus scrapes the FastAPI worker directly at `127.0.0.1:18080/metrics`. The browser-facing proxy returns HTTP 404 at `/metrics`. Metrics are opt-in through the dependency extra and `OPSPILOT_PROMETHEUS=1`. Labels contain fixed route patterns, status classes, and named workflow or reader categories. They omit request text, record and user identifiers, SQL, and credentials. The PostgreSQL readiness gauge uses the existing scoped reader for a bounded probe. [Listener map](LINUX_NETWORKING.md) · [Prometheus client instrumentation](https://prometheus.github.io/client_python/instrumenting/)

## Install and verify

Use an isolated Ubuntu guest with the [Phase 3 database profile](LINUX_DATABASE.md). Add the official signed Grafana OSS source for ARM64. Mask the three package units before a first installation so their stock listeners cannot start while configuration is being staged. On an already configured guest, check current service ownership and state first.

```sh
sudo systemctl mask --runtime grafana-server.service prometheus.service prometheus-node-exporter.service
sudo apt-get install --no-install-recommends grafana prometheus prometheus-node-exporter
```

Copy the files under [deploy/linux/monitoring](../deploy/linux/monitoring) into the package paths.

| Repository configuration | Ubuntu destination |
| --- | --- |
| `prometheus.yml` and `opspilot-alerts.yml` | `/etc/prometheus/` |
| `prometheus.service.conf` | `/etc/systemd/system/prometheus.service.d/opspilot.conf` |
| `node-exporter.service.conf` | `/etc/systemd/system/prometheus-node-exporter.service.d/opspilot.conf` |
| `grafana/grafana.ini` | `/etc/grafana/grafana.ini` |
| `grafana/provisioning/` YAML files | Matching subdirectories under `/etc/grafana/provisioning/` |
| `grafana/dashboards/*.json` | `/var/lib/grafana/dashboards/opspilot/` |

The service files and dashboards are root-owned. Give the Grafana service group read access to its INI and provisioning files. Use the lab's [SSH profile](../deploy/linux/opspilot-tunnel.conf) and validate its effective forwarding limit with `sshd -t` before reloading. The normal first-time start and smoke checks follow.

```sh
promtool check config /etc/prometheus/prometheus.yml
sudo systemctl unmask --runtime grafana-server.service prometheus.service prometheus-node-exporter.service
sudo systemctl daemon-reload
sudo systemctl enable --now prometheus-node-exporter.service prometheus.service grafana-server.service
ss -lnt '( sport = :3000 or sport = :9090 or sport = :9100 )'
```

For the API release, install the [operator scripts and profiles](LINUX_OPERATIONS.md). Build the candidate with `uv sync --locked --extra postgres --extra embeddings --extra monitoring` and the pinned BGE files. Deploy it using `sudo ./deploy.sh RELEASE postgres-monitoring`. The profile health check verifies PostgreSQL-backed fixture queries and the private scrape. To restore the preceding API release and remove its metrics endpoint, use the same tool with `--rollback`. You can stop the three monitoring units independently.

```sh
curl --noproxy '*' -fsS http://127.0.0.1:9090/api/v1/targets
curl --noproxy '*' -fsS http://127.0.0.1:18080/metrics
journalctl -u grafana-server.service -u prometheus.service -u opspilot.service -n 40 --no-pager
```

Try one policy investigation in OpsPilot. After the next scrape, find its aggregate workflow outcome in Grafana. A single successful scrape shows that Prometheus collected data. The Postgres panel separately answers whether the reader could query the database.

## Recorded verification

[Phase 6 reliability drills and alert evaluation](LINUX_RELIABILITY.md) · [Phase 7 administrator diagnostics](LINUX_AIOPS.md)

On 7 December 2026, the Ubuntu build passed 63 tests with seven opt-in live database tests skipped. Both scrape targets were up, all 30 dashboard expressions were accepted, and Grafana displayed live OS and database metrics. Synthetic requests demonstrated a completed investigation, scope denial, and a simulated purchase. The raw app scrape omitted the exercised request text, record IDs, quote identifier, and SQL. The guest interface denied all three monitoring ports. Optional Ollama inference remained off.

The VM had about 3.1 GiB of available memory before installation and 2.8 GiB available after deployment and browser checks, with zero swap at both readings. These were snapshots under different activity levels. Grafana's cgroup reported about 266 MiB anonymous memory and 335 MiB file-backed memory in one post-deployment snapshot. The VM clock initially lagged the Mac by about 51 minutes. Restarting its existing time-sync service restored agreement before the dashboard verification. [Milestone record](../PLANS.md#linux-lab-phase-5)
