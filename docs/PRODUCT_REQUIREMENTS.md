# Product requirements

**Status:** Proposed · **Business:** Harbor Finch Logistics · **Audience:** Business Analyst, Operations Manager, System Administrator

## Business problem and objectives

Operational answers currently require a person to assemble shipment data, search policy documents, and prepare explanations and requests across multiple systems. OpsPilot should shorten that process while retaining a visible trail from question to authorized result. Objectives are to answer a bounded set of questions accurately, surface uncertainty, keep proposed actions under human control, and demonstrate reproducible engineering evidence.

## Personas and permissions

| Role | Need | Permitted access and actions | Boundary |
|---|---|---|---|
| Business Analyst | Investigate delivery and costs and build reports | View assigned hubs and approved datasets and documents, run read-only analysis, inspect own runs, export allowed reports, and propose simulated purchase requests | Cannot approve or execute purchase actions. Exports use the same scope as the source run. |
| Operations Manager | Monitor assigned operations and decide on requests | View assigned hubs and departments, use analytical views and documents, inspect scoped runs, and approve or reject eligible requests from another user | Cannot self-approve or change roles. Approvals bind to one immutable proposal revision. |
| System Administrator | Maintain users, environments, and platform health | Manage role mappings, approved sources, and tool configuration. View operational metrics and audit metadata. | Administrative access grants no business dataset, document-content, or approval permission by default. |

The default demo Analyst can see all three hubs. A second Analyst is East-only. The demo Manager can approve procurement requests for the East operations department. Test accounts and identities are synthetic. The permission matrix is enforced at the API, repository, and tool boundaries. See [security design](SECURITY_DESIGN.md).

## Use cases and feature priorities

| Priority | Product behavior | Release |
|---|---|---|
| Essential | Explain the change in on-time delivery between the last two complete months, with exact counts, percentages, a bar chart, permitted SQL, status events, and evidence references | MVP |
| Essential | Clarify missing or unsupported metric/scope, return empty results without speculation, keep run history, and enforce analytical permissions and query limits | MVP |
| Essential | Ship a fixture-backed demo, an on-device model smoke check, accessible status and table, and local unit, database, and browser gate tests | MVP |
| Desirable | Investigate hub capacity, expenses, supplier reliability, inventory shortages, and complaint trends using additional vetted analytical templates | Portfolio release, prioritized by demo value |
| Desirable | Retrieve the applicable procurement or expense rule with versioned citations, answer a combined SQL-and-policy request, and export one structured management report | Portfolio release |
| Desirable | Draft and submit one simulated purchase proposal to an authorized manager. Show approval, rejection, expiration, and durable history. | Portfolio release |
| Desirable | Show basic Knowledge Base, Approval Centre, Evaluation Dashboard, admin permissions and source status, using locally stored results | Portfolio release |
| Optional | Hybrid search, reranking, HNSW, additional local models or simulated connectors, multi-agent workflows, advanced report scheduling, full dashboard catalog, and richer visual analytics | Add only against a measured problem |

**Outside the portfolio release:** real transactions or integrations, arbitrary SQL and shell tools, tenant billing, unrestricted document upload, open-ended autonomous agents, automated employee decisions, public self-signup, enterprise SSO provisioning, high availability, and compliance certification. The design supports a later multi-organization model through explicit scoping. The first environment contains synthetic tenants and no real organizational records.

## Functional requirements and acceptance

| ID | User story | Acceptance criterion |
|---|---|---|
| PR-01 | As an Analyst, I can ask a delivery question in my own words. | Exact question and a paraphrase resolve to the delivery-comparison intent. “It dropped last month” requests a metric clarification and invokes no SQL. |
| PR-02 | As an Analyst, I can inspect the data behind an answer. | Chart, table, and prose render from the same typed facts. The run shows permitted normalized SQL, dataset version, period, filters, row counts, and an evidence reference. |
| PR-03 | As an Analyst, I can keep working if my connection drops. | Reloading and reconnecting to the run recovers the event sequence and final result without starting a second run. |
| PR-04 | As an Analyst, I can inspect the policy that applies. | The answer displays the authorized document title, version, section, and excerpt. Missing or contradictory evidence is identified and the claim is withheld. |
| PR-05 | As a Manager, I can decide on a clearly specified request. | The approval screen shows the immutable payload, policy reference, scope, expiration, and requester. The correct actor can approve once. A rejected, expired, changed, or out-of-scope proposal has zero simulated effects. |
| PR-06 | As an Admin, I can explain how the system performed. | Role changes and run outcomes appear in scoped audit views. Evaluation view shows versioned case counts and actual results only after evaluation runs. |
| PR-07 | As a user, I can export an evidence-backed report. | A permitted run yields a CSV data export and printable report view with source references in the portfolio release. Access is checked again at export. |

## Non-functional and security targets

- **Correctness.** Canonical delivery case matches every reference count, rate, and contribution. Use deterministic rounding and explicit denominator. Display data freshness and scope. Model-generated prose cannot change verified figures.
- **Responsiveness.** Initial targets are p95 first persisted progress within 2 seconds and p95 successful warm on-device SQL workflow within 20 seconds on the defined smoke workload. Report cold starts separately. Two active workflows on the Mac, one ingestion worker.
- **Reliability.** Reconnectable progress, classified errors, bounded retries, and restart-safe approvals. No duplicate effect in replay tests. Log a trace ID and stable error code without private reasoning or raw secrets.
- **Accessibility.** Keyboard-operable workspace and approvals, visible focus, text/table equivalents for charts, visible status beyond color, restrained live region announcements, and a WCAG 2.2 AA target for key flows.
- **Security.** Default deny, scoped data and docs, restricted read-only SQL role, separate application write role, simulated actions only, unit/integration security checks, and trace redaction. Use approved sources and no production credentials. Refer to [security design](SECURITY_DESIGN.md).
- **Outcome metrics.** The gate is 100% for all critical enforcement cases and the canonical analytic counts. Proposed model quality, recovery, latency, citation, and local resource thresholds are specified in [evaluation](EVALUATION_STRATEGY.md). No performance or quality score has been measured.

## Verify the first workflow

1. Use fixture `harbor-finch-v1`, the fixed demo date, and the Analyst with permission for all three hubs. Start with the fixture model. Ask, “Why did our on-time delivery rate decrease last month?”
2. Watch the run show queued, intent, SQL validation, query completed, analysis, and terminal status. Check that the evidence drawer exposes the actual approved query and scope. The query should read only the approved delivery view and return the two requested months.
3. Independently group the seeded shipments using the reference rules in [database design](DATABASE_DESIGN.md#ground-truth-contracts). Verify November **930/1,000**, December **860/1,000**, and **−7.0 percentage points**. East changes from **372/400** to **312/400**, adding **60 of 70** late deliveries across the network. The chart and table must use these same result cells.
4. Confirm that the explanation calls this a contribution and identifies the simulated reason-code evidence separately if available. It should avoid treating a volume change or correlation as proven cause.
5. Ask “Why did it drop?” and confirm a clarification with zero SQL runs. Repeat with an East-only Analyst and confirm that only East figures appear. Retry the original POST with the same idempotency key and reconnect mid-run. Verify a single logical run with a consistent final status and history.
6. Required automated gate: date and denominator unit tests, strict tool schema and disallowed fragment tests, a real PostgreSQL scope test, a fixture end-to-end API test against the reference answer, an SSE reconnect/idempotency check, and one Playwright path that verifies counts, chart alternative, and evidence. A repeatable smoke check with the approved local model is the gate for any claim of on-device AI. Label fixture and on-device results separately.

## Frontend design

Use an application shell with a persistent left navigation, top workspace context and date range, and a scoped profile menu. Menu visibility mirrors permissions for navigation convenience. API authorization remains authoritative.

| Navigation and page | MVP behavior | Portfolio behavior |
|---|---|---|
| Overview · Business Overview Dashboard | Landing panel with delivery KPI and an entry point into the exemplar workflow | KPI comparison, hub filter, and links into investigations |
| Workspace · AI Operations Workspace | Ask, execution status, answer, chart/table, and evidence | Policy citations, proposal card, export, and reconnect affordances |
| Knowledge · Knowledge Base | Deferred | Search vetted documents, view revisions and cited sections |
| Data · Data Explorer | Approved metric details via the evidence drawer | Catalog of allowed metrics, scopes, and sample aggregates |
| Activity · Workflow Execution History | Own recent runs and status | Filterable history, allowed team scope, and trace summaries |
| Approvals · Approval Centre | Deferred | Assigned review queue and immutable proposal detail |
| Quality · AI Evaluation Dashboard | Deferred | Latest evaluated versions, pass/fail counts, latency and token consumption |
| Settings · Administration and Settings | Deferred | Role mappings, source health, run errors, audit metadata |

```text
Overview
  [Harbor Finch Logistics] [Dec 2025] [Analyst]
  On-time delivery    86.0%   ↓ 7.0 pp
  [Investigate decline]       Recent runs

AI Operations Workspace
  [Ask about delivery, inventory or policy...] [Run]
  ┌─ Execution ───────────────┬─ Evidence ─────────────┐
  │ Intent ✓ SQL validated ✓  │ Scope · period        │
  │ Query complete ✓           │ SQL · query row count │
  │ Answer and warnings        │ Sources · citations   │
  │ [Chart] [Table]             │ [Export when allowed] │
  │ Approval card when paused  │ Run ID · timings      │
  └────────────────────────────┴───────────────────────┘

Approval Centre
  [Assigned] [Decided] [Expired]
  Queue: requester · amount · department · expiry
  Detail: immutable proposal · policy · audit history
  [Reject with reason] [Approve simulated action]
```

Component tree: `AppShell → SidebarNav / WorkspaceHeader / RouteOutlet`. Workspace route owns `QuestionComposer`, `RunTimeline`, `ResultPanel` (answer, chart, data table), `EvidenceDrawer`, and `ApprovalCard`. Shared pieces include semantic status chips, empty/error states, progress announcers, confirmation dialog, and data table primitives. Keep routes and filters in the URL, local controls in React component state, and normalized run snapshots/events in a small reducer keyed by run and event ID. Centralize typed API calls. Add a server-state library only if duplicated cache/invalidation logic shows up. The backend records canonical status.

Visual system: slate text and navigation, cool white surface, teal for interactive primary actions, amber for review, red for failures, and neutral gray for incomplete data. Use a system sans stack, monospace for SQL, a 4 px spacing unit, compact enterprise tables, and responsive panels that stack on narrow screens. Underline or label controls and pair every status with text and icon. Stream user-safe activity summaries and validated results. Exclude private model reasoning and raw provider output.
