# Development roadmap

Plan for **76–98 hours** for the local portfolio release, including local model setup, debugging, and writing. A workable part-time schedule is about 10–12 hours per week across eight weeks. At 8 hours/week reserve roughly 10–13 weeks for core scope. The MVP gate at the end of phase 2 costs **27–35 hours**. At the end of each phase, update [PLANS.md](../PLANS.md) with evidence and complete the [knowledge check](LEARNING_GUIDE.md).

## Phase 0 · Foundation · Week 1 · 5–7 hours

- **Learn:** macOS ARM64 versus Linux container architecture, local CLI versus daemon, reproducible runtimes, and migration safety.
- **Build toward:** a documented, verified execution environment with a clean project boundary.
- **Tasks:** inspect workspace and existing plans, verify native Node/Python and CLI paths, check known Colima socket and Docker daemon status using the review commands, and plan local Postgres 18 initialization and least-privilege roles. After authorized setup, establish Git/ignore conventions and draft project configs, pin versions and lockfiles, validate the Compose file without starting it, then verify server availability if allowed.
- **Dependencies and blockers:** approved work session, Docker daemon availability, ARM64 image support, and native package wheels. Preserve existing profiles and data. The prior audit established CLI presence, while daemon readiness, DB availability, and local model installation/readiness require verification.
- **Deliverables and tests:** verified versions, app/root layout, fixture-only dev configuration choices, Compose manifest review, service/privilege smoke procedure, and a list of unresolved access issues.
- **Done when:** the Phase 0 record identifies runtime targets and DB initialization/rollback, and the Docker and DB readiness checks are recorded as verified or blocked. A service-free mock plan remains available while database work waits.

## Phase 1 · First vertical slice · Weeks 1–2 · 12–15 hours

- **Learn:** data grain, business time, typed boundaries, least privilege, and why one immutable fixture gives a stronger oracle than sample model prose.
- **Tasks:** implement later in small increments: migration and fixture → approved SQL view and typed query → simple direct baseline → FastAPI endpoint → React question, result, and plot. Add strict candidate validation, read privileges, source proof, and local fixture identity. Use deterministic model fixtures for this slice.
- **Dependencies and blockers:** phase 0, PostgreSQL readiness, canonical cohort, allowed scope list. Resolve fixture mismatch before UI work. The slice is designed to run offline after dependency setup.
- **Deliverables and tests:** one direct end-to-end workflow, README quick start draft, deterministic ground-truth unit tests, database deny cases, and a gold manual verification.
- **Done when:** the app shows the reference chart, table, and evidence in mock mode, with correct denial/ambiguity behavior. Document actual outputs and benchmark the direct path later.

## Phase 2 · Agent orchestration · Week 3 · 10–13 hours

- **Learn:** graph state/edges, constrained tool calling, structured output, SSE, and real execution versus browser connections.
- **Tasks:** introduce one graph with an explicit routing contract, model stub/adapters, claimable DB job, bounded retries, event journal, and browser status. Persist run/evidence records and test reconnect. Once the fixture flow works, integrate native Ollama with Qwen3 4B Q4 after approved setup. Keep two executor slots and one generation slot.
- **Dependencies and blockers:** valid phase 1 reference path, protocol/schema design, proxy SSE behavior. Keep a thin graph and avoid parallel tool fan-out.
- **Deliverables and tests:** complete MVP with failure states and run history, graph branch tests, schema failure and timeout fixtures, one Playwright test for the exact KPI and evidence, and replay/idempotency integration tests.
- **Done when:** manual verification and required automated gates in [product requirements](PRODUCT_REQUIREMENTS.md#verify-the-first-workflow) pass. Verify a smoke case with the approved on-device model and record its digest and timings separately from fixture tests. The rest of the project proceeds only after this gate.

## Phase 3 · Knowledge retrieval · Week 4 · 9–12 hours

- **Learn:** chunking, dense similarity, relevance labels, evidence attribution, and document-level permissions.
- **Tasks:** add Markdown sources, version/role grants, ingestion, fixture embeddings and retrieval, and exact vector search with cached local BGE-small CPU embeddings. Surface verified citations and one combined SQL/policy case.
- **Dependencies and blockers:** PostgreSQL extension readiness, authoritative policy fixtures, an approved local embedding model installation for measured retrieval. Reuse published revisions and write deterministic fallback tests.
- **Deliverables and tests:** corpus manifest, retrieval and citation UI, version history, recall harness, and adversarial/negative fixture cases. Test historical, superseded, and inaccessible revisions.
- **Done when:** canonical policy cases cite the right version and scope, unsupported queries abstain, measured fixture gates pass, and on-device retrieval quality is labeled according to mode.

## Phase 4 · MCP and approval · Week 5 · 12–15 hours

- **Learn:** MCP trust boundaries, checkpoint replay, immutable consent, and idempotent effects.
- **Tasks:** implement one configured stdio MCP server and one simulated purchase tool. Add proposed purchase storage, manager review screen, job/interrupt persistence, resume, expiry, and scope checks. Add audit and effect ledger in the same DB.
- **Dependencies and blockers:** working graph and app policies, modern MCP SDK with verified chosen version, safe checkpoint schema. Use simulator-only targets and keep one proposal pending per workflow.
- **Deliverables and tests:** demo proposal with an immutable review and an effect receipt, duplicate/concurrent decision tests, unauthorized and stale decisions, worker restart after commit, and exactly-one effect check.
- **Done when:** valid approval reaches one deterministic simulated effect. Rejection, expiry, unapproved and stale paths produce zero effects.

## Phase 5 · Evaluation and observability · Week 6 · 9–12 hours

- **Learn:** oracle and baseline design, model variance, throughput/latency trade-offs, and data-safe instrumentation.
- **Tasks:** materialize the case specification, implement deterministic graders, record holdout and manifests, compare B0/A1, and instrument model/retrieval/tool/approval spans. Write sanitized diagnostics and aggregate run metrics to local logs and PostgreSQL.
- **Dependencies and blockers:** readable event/evidence schemas, frozen fixtures, actual trace redaction. Run full model comparisons separately from indexing and browser tests to avoid confounding the measurements.
- **Deliverables and tests:** mock suite, actual pass/fail report with denominators, instrumentation tests, and a fact sheet distinguishing mock, measured, and planned items.
- **Done when:** regression suite runs from an immutable dataset with signed-off critical cases and trace scrub controls. Label postponed workloads rather than filling in estimates as results.

## Phase 6 · Authentication, hardening, and tests · Week 7 · 11–14 hours

- **Learn:** OIDC, session protection, RBAC versus resource policy, and tests at the business-effect boundary.
- **Tasks:** enforce the role and scope matrices, test CSRF and auth failure paths, close export/SSE object authorization gaps, and harden logs, approvals, retries, and rate controls. Use loopback fixture identity for the demo. If the OIDC learning exercise is approved, use a local Keycloak profile and HTTPS origin.
- **Dependencies and blockers:** maintained auth library for the optional exercise, permission to start Keycloak, and a loopback HTTPS origin for that exercise. Permission boundaries already exist from phase 1.
- **Deliverables and tests:** documented trust model, role/organization matrix, tests for read scope, forged/expired session, approvals and public effect counts, two core browser journeys.
- **Done when:** 100% critical authorization cases pass. Verify role separation in the local demo. Validate OIDC session and CSRF behavior separately if the optional local profile is used.

## Phase 7 · Local release and case study · Week 8 · 8–10 hours

- **Learn:** local packaging and reproducible automated checks, communicating trade-offs, and making defensible claims.
- **Tasks:** create local fixture-based test and build checks, package the loopback demo, verify it with cached assets and non-loopback requests denied, document setup/API and ADRs, and record a short local demo video. Use the current run scores and benchmarks once measured.
- **Dependencies and blockers:** stable fixture and on-device demos, cached dependencies, and actual artifacts.
- **Deliverables and tests:** README, diagram links, test/eval report, runnable demonstration path, interview case study, and demonstrated clean-checkout smoke process.
- **Done when:** a reviewer can reproduce the demo under the documented prerequisites and locate measured evidence for each portfolio claim.

## Critical path and control

Phase 0 DB → canonical fixture + role/policy boundary → deterministic workflow → LangGraph and SSE → versioned evidence and durable approvals → mock eval and role tests → local portfolio packaging. The RAG and approval extensions can develop independently after the MVP contract, one at a time for a single developer. Stretch work includes hybrid ranking, HNSW, a measured 8B model comparison, local OIDC, multi-agent design, full dashboards, and additional simulated MCP connectors.

## Portfolio deliverables and evidence

| Deliverable | What to include |
|---|---|
| GitHub README and setup | Problem and three roles, one canonical workflow, labeled fixture/on-device modes, exact quick start after tools exist, constraints, map to docs, local setup and offline-demo prerequisites, and permission boundaries. |
| Architecture and API | Mermaid diagrams and major decisions, OpenAPI link or exported spec, example request/output from synthetic data, SSE events, error contracts, migrations, and recovery procedure. |
| Evaluation and benchmarks | Case versions/dates, stage-specific denominator and threshold, comparison B0 vs A1, p50/p95/tokens per second and environment, fixture and on-device modes, failure recovery and limitations. Each quantitative claim needs an artifact. |
| Demonstration script | 0:00 describe Harbor Finch problem; 0:25 run the example and verify the chart and counts; 1:10 show evidence and an unsupported request; 1:40 show the simulated approval and audit if available; 2:30 show evaluation results and one measured trade-off. |
| Case study and limitations | Architecture rationale, evidence chain, approval safety, local compute controls, small-corpus and single-developer constraints, and triggers for scaling. Highlight evidence of engineering rather than UI breadth. |

**LinkedIn draft for use after implementation:** “I’m building OpsPilot AI, a portfolio project for a fictional logistics company. It explores how a natural-language operations question can become a scoped SQL query and a verifiable chart, and how a proposed business action can wait for human approval. The case study explains the architecture decisions, synthetic data, and evaluation setup.” Update tenses and examples at publication.

**Resume bullet templates for use after verification**

- Built a scoped operations analytics workflow with FastAPI, PostgreSQL, and LangGraph, returning traceable SQL evidence and charts on a reproducible synthetic dataset.
- Implemented a restart-safe simulated approval flow using durable checkpoints and idempotent writes. Verified [actual result] across [case count] security and replay checks.
- Evaluated [baseline and workflow] against [actual dataset and model version], measuring [observed correctness, p95, and tokens per second] and documenting the primary trade-off.

Use interview examples tailored to the role. For **AI Engineer**, explain schema-constrained tool intent, evidence faithfulness, and eval denominators. For **Applied AI Engineer**, describe choosing the metric, mapping access and policy, and measuring credible business behavior. For **Software Engineer**, trace API/session trust boundaries, SSE replay, transactional idempotency, and how a clean checkout reproduces the local demo. [Learning guide](LEARNING_GUIDE.md)
