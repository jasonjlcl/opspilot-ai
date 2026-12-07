# OpsPilot AI — Delivery plan

**Status:** Local release verification is complete. All 68 Python tests passed with live PostgreSQL, pgvector, and cached BGE enabled. The updated Chrome regression passed, and the user reported completing the process-wide offline smoke. · **Release verified:** 2 December 2026

**Project:** Fictional Harbor Finch Logistics

The local-only decision covers model generation, embeddings, data storage, observability, identity, automated tests, and the demo. Setup can use approved package and model downloads. Routine runs use local files and services. The recurring service-fee target is **$0/month**.

## Milestones and progress

| Gate | Status | Dependency | Evidence required |
|---|---|---|---|
| Planning | Complete | Attached brief and prior hardware report | All 14 planning docs, scoped architecture, fixture truth, and 36 evaluation cases |
| Phase 0 foundation | Verified | Start Colima from macOS Terminal for the PostgreSQL workflow | Python 3.13, Node 26, and the dedicated Colima Docker context verified. Lockfiles and local Compose configuration checked. |
| Phase 1 direct slice | Verified in fixture and PostgreSQL modes | Dedicated local PostgreSQL service for live checks | GT-01, database scope, reader privileges, and repeatable seeding passed against PostgreSQL 18.7. |
| Phase 2 MVP | Verified | Local dependency setup and installed Chrome for browser regression | LangGraph matched the direct baseline. Qwen3 4B passed the on-device delivery workflow. The Playwright regression passed in macOS Terminal. |
| Phase 3 RAG | Fixture corpus verified in process and in live pgvector | Dedicated Colima profile for database reruns | Both rankers matched across all 68 policy evaluation cases. The fresh holdout had ten of ten in the top five and nine correct returned citations. |
| Phase 4 approval | Local fixture flow verified | Standard local dependencies and private journal | A single graph resumes a durable review and calls one MCP stdio tool. Denial, replay, expiry and crash recovery passed. |
| Phase 5 eval and telemetry | Fixture, cached BGE, live pgvector, and Ollama CPU checks verified | Broader planning-case coverage | Delivery passed eight cases per path. Policy passed six and purchase passed five per mode. A real Ollama CPU response recorded 172 input and 11 output tokens. |
| Phase 6 security | Fixture role, stream, and export checks passed | Optional local OIDC exercise | Run reads, history, resumable streams, and exports enforce the fixture role and scope. Both report formats were downloaded and checked in the in-app browser. |
| Phase 7 local portfolio | Verified for the local fixture release | Cached dependencies and a dedicated loopback database for reruns | All seven live database checks passed. The updated Chrome regression passed in macOS Terminal, and the user reported completing the process-wide offline smoke there. |

## Remaining implementation

- **Follow-up work.** Expand corpus and workflow evaluation coverage as supporting analytics are added. Track the remaining mileage and purchase-approval retrieval misses.

## Decisions and approval points

| Decision | Proposed value | State |
|---|---|---|
| MVP workflow and dataset | On-time delivery decline, Harbor Finch Nov–Dec 2025 fixture, fixed January 2026 demo clock | Implemented for the first comparison; annual corpus is planned |
| MVP topology | Modular monolith, scoped SQL, one graph, no Redis, two workflow slots | Proposed in [ADR 0001](docs/adr/0001-initial-architecture.md) |
| Development location | The existing OpsPilot planning directory also contains the initial application and tests. | Selected for this implementation |
| Delivery readers | Default SQLite for the self-contained demo. Optional PostgreSQL with separate login roles and a view that enforces scope. | Both readers verified. Live tests confirmed the East-only scope and the restrictions on reader roles. |
| Run storage | A private SQLite journal holds read-only investigations and progress events in fixture or PostgreSQL-reader mode. | Implemented. The journal works without Colima. |
| Model runtime | Fixture default. Native Ollama with Qwen3 4B Q4 for one on-device workflow, plus cached BGE-small CPU embeddings in phase 3. | Ollama 0.40.19 and Qwen3 4B cached in the workspace. Standalone structured CPU inference verified. |
| Local service operations | Use a dedicated Colima profile at 4 vCPU / 4 GiB. Keep existing profiles and data intact. | Started from macOS Terminal. The PostgreSQL verification used a temporary Compose project inside the dedicated Colima profile. |
| Local-only operations | Local PostgreSQL, loopback services, local traces and checks, $0/month recurring service-fee target. | User decision confirmed |

## Proposed repository tree

The first slice is in `apps/api/src/opspilot` and `apps/web/src`, with tests in `tests/`. The tree below is the intended layout as later phases add capabilities.

```text
opspilot-ai/
├── README.md                       # setup, demo, results, limitations
├── AGENTS.md                       # agent and contributor conventions
├── PLANS.md                        # milestones, decisions, approval, evidence
├── .gitignore                      # credentials, outputs, caches, generated data
├── .env.example                    # documented names, safe defaults and no credentials
├── .python-version                 # verified Python 3.13 line
├── .mise.toml                      # pinned Node 26 runtime configuration when used
├── pyproject.toml                  # Python dependencies, packaging, tool settings
├── uv.lock                         # backend and eval dependency lock
├── compose.yaml                    # local PostgreSQL and test service settings
├── apps/
│   ├── web/
│   │   ├── package.json            # frontend commands and dependencies
│   │   ├── package-lock.json       # reproducible npm resolution
│   │   ├── src/{app,features,components,api}/
│   │   └── tests/                  # Vitest UI state and primitives
│   └── api/
│       ├── src/opspilot/
│       │   ├── api/                # FastAPI routes, REST and SSE contracts
│       │   ├── domain/             # facts, authorization, policies and schemas
│       │   ├── workflows/          # state, nodes, dispatcher and job leasing
│       │   ├── tools/              # registry, analytics, retrieval and report
│       │   └── adapters/           # PostgreSQL, providers, storage and telemetry
│       └── migrations/             # Alembic env, schema versions and privileges
├── infrastructure/
│   └── local/                      # bootstrap policy, volumes and local demo runbook
├── data/
│   ├── manifests/                  # seed and fixture provenance
│   ├── synthetic/                  # generator inputs and fixture rules
│   └── documents/                  # versioned fictional policies/reports
├── evaluations/
│   ├── cases/                      # curated case definitions and split keys
│   ├── graders/                    # reference queries and deterministic checks
│   └── artifacts/                  # measured run outputs, safe to publish only after review
├── scripts/                        # reviewed setup, seed and eval entry points
├── tests/{unit,integration,e2e}/   # Python, Postgres boundary, and Playwright flows
└── docs/
    ├── PROJECT_OVERVIEW.md
    ├── PRODUCT_REQUIREMENTS.md
    ├── SYSTEM_ARCHITECTURE.md
    ├── AGENT_DESIGN.md
    ├── DATABASE_DESIGN.md
    ├── RAG_DESIGN.md
    ├── SECURITY_DESIGN.md
    ├── EVALUATION_STRATEGY.md
    ├── DEVELOPMENT_ROADMAP.md
    ├── HARDWARE_AND_COST_BUDGET.md
    ├── LEARNING_GUIDE.md
    ├── adr/0001-initial-architecture.md
    └── api/                        # eventual contract examples and OpenAPI export
```

**Configuration environments.** Development and demo use untracked settings, loopback endpoints, cached model assets, and a dev-only database. Tests default to a deterministic model, fixture identity, generated placeholder settings, and disposable DB state. Keep a separate demo profile, fail startup if a service binding is public, and run migrations with a dedicated role. Generated artifacts are ignored by default and reviewed before any later publication.

## First implementation session evidence

- Built the seeded two-month fixture and the React → FastAPI → fixed SQL → result path. Verified 930/1,000 in November, 860/1,000 in December, −7.0 pp, and East Hub accounting for 60 of the 70 additional late deliveries.
- Ran 16 automated tests and the TypeScript/Vite build. The browser showed the table, chart, and executed SQL, filtered an East-only investigation, denied a North Hub request from that identity, and requested clarification for an ambiguous question.
- Used scoped demo identities and an in-memory fixture database for the first end-to-end check.

## PostgreSQL integration session evidence

- Added the PostgreSQL 18 Compose service, transactional schema bootstrap, repeatable fixture seeding, and separate read-only analyst logins. The PostgreSQL reporting view scopes rows by authenticated login. Both adapters run through the existing FastAPI route.
- Verified the default fixture result, PostgreSQL adapter routing and parameter binding, secret-file handling, Compose syntax, uv lock, and frontend build.
- Started PostgreSQL 18.7 on the dedicated Colima profile and bootstrapped all 2,004 synthetic rows. The full suite passed 30 tests, including all five live PostgreSQL checks. Those checks cover fixture parity, organization and hub scope, denied database privileges, repeatable seeding, and the durable worker's use of the scoped PostgreSQL reader. The temporary database was removed after verification. [Verification commands](docs/SETUP_GUIDE.md#verify-locally)

## Durable run session evidence

- A delivery request saves a run and an initial event in one transaction. A local worker claims runs with expiring leases. A duplicate request with the same key and question reuses the saved run. A stale worker cannot overwrite the result after lease recovery.
- A demo actor can replay progress by `Last-Event-ID`, reopen their last ten runs, or reconnect after a browser reload. Fixture identities and the bounded SQL path remain the authority for allowed data.
- The production frontend build passed. In the browser, the all-hubs analyst reopened the 93.0% to 86.0% fixture result after reload. The East-only analyst had an empty run history.
- The worker now records intent, query validation, query completion, and analysis progress. The browser reopened the saved result and full sequence after reload. An East-only analyst's North Hub request showed a denial and stopped before the query stage. The updated fixture suite passed 25 tests, the frontend production build passed, and a client smoke check verified cursor replay after an interrupted stream. The five live PostgreSQL tests were skipped on this run.
- [The setup guide](docs/SETUP_GUIDE.md#postgresql-delivery-reader) includes the dedicated Colima commands for a normal macOS Terminal. Runtime and event verification in fixture mode can proceed independently.

## LangGraph implementation evidence

- Locked LangGraph 1.2.25 and used one compiled graph for request validation, scoped reading, and deterministic analysis. Clarification exits before the SQL node. Scope denials produce a saved failure. The existing SQLite journal persists runs and events, and an interrupted read-only run can restart after its lease expires. [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- The full suite passed 31 tests, including all five live PostgreSQL checks. The graph matched the direct API response and used the East-only PostgreSQL reader. External tracing stayed disabled inside the graph when enabled by its caller. The frontend build and standard-library baseline command passed. The temporary database was removed after verification.
- Added a standalone Ollama smoke command with a fixed synthetic prompt, strict response validation, a loopback connection, and bounded I/O. Its mock tests cover the request and measurements, malformed output, and timeout handling. [Smoke command](docs/SETUP_GUIDE.md#local-delivery-intent-checking)

## On-device model evidence

- Installed the official Ollama 0.40.19 macOS archive under `.opspilot-runtime/` after verifying its published SHA-256. Cached Qwen3 4B Q4_K_M (2,497,293,931 bytes), model digest `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`. The server listened on loopback with cloud features disabled and was stopped after verification. [Ollama release](https://github.com/ollama/ollama/releases/expanded_assets/v0.40.19)
- Metal failed to initialize in this session. The CPU run used `LLAMA_ARG_DEVICE=none` and confirmed zero GPU-resident bytes. The first prompt classified correctly when cold but returned clarification on a warm retry. After adding relative-period examples and fixing the seed, one cold request and three immediate warm requests all returned `delivery_comparison`.
- Cold round trip was **3,964.9 ms**, including **1,776.0 ms** of model loading. Warm round trips were **406.7, 415.1, and 409.7 ms** with the model resident and the same prompt. Each returned 172 input tokens and 11 output tokens. These samples cover one synthetic classification. The JSON record is `.opspilot-runtime/qwen3-smoke.json`.
- The opt-in delivery graph now uses the same structured classifier after the server validates the request. It records confirmation, clarification, or a rule-based fallback. It leaves authorization, SQL parameters, and calculations to server code. An East-only analyst's North Hub request was denied before model inference or SQL. An API test with the Ollama process stopped verified the fallback event and the exact baseline result.
- The full local API run from submission through SSE and final result took **4,557.3 ms cold** and **784.1, 839.6, and 764.9 ms warm** on CPU with SQLite fixtures. Qwen3 confirmed all four comparisons, and the results matched the direct baseline of 93.0% to 86.0%. The browser showed the model confirmation and SQL evidence. The JSON measurements are in `.opspilot-runtime/qwen3-delivery-flow.json`.
- The fixture and model mock suite passed **33 tests**, and the frontend build passed. Five live PostgreSQL tests were skipped because the Colima profile was stopped. The prior live PostgreSQL verification is recorded above.

## Browser regression evidence

- Locked Playwright 1.65.2 and added one end-to-end fixture journey. It checks the chart and counts, parameterized SQL evidence, progress replay, and East-only authorization. Temporary services and run data are isolated from the normal workspace.
- Playwright discovered the test and started both services. Chrome aborted at macOS app registration in the restricted command session before the assertions ran. The same browser journey passed in the in-app browser against the isolated services. The Python suite passed **33 tests** with five live PostgreSQL checks skipped, and the frontend build passed.
- The test passed in Chrome when run from macOS Terminal on 2 December 2026. Playwright's local result recorded `passed` with no failed tests. [Browser regression command](docs/SETUP_GUIDE.md#browser-regression)

## Policy fixture verification

- The initial corpus contains seven checksummed Markdown revisions across six synthetic policies. A scoped lookup filters by identity, organization, and effective date before phrase matching. Citation retrieval and reopened runs recheck access. Tests confirmed exact source offsets, the meal policy revision boundary, abstention, and concealed denial.
- The in-app browser showed EXP-001 v1 at SGD 100 for 10 November and v2 at SGD 120 for the fixed demo date. The combined run showed the 93.0% to 86.0% delivery result and WH-003 v1 §4 with the 110% sort-load rule. A restricted supplier-policy search showed no excerpt. The frontend build passed, and the fixture suite passed 37 tests with five PostgreSQL tests skipped.

## Semantic retrieval evidence

- Cached BAAI BGE-small-en-v1.5 at revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`. The optional environment uses ONNX Runtime 1.32.0 on CPU. The runtime verifies both artifact hashes and disables ONNX Runtime telemetry. It uses exact in-process scoring over authorized, date-effective clauses on the seven-revision fixture corpus. [Pinned model files](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a)
- The cached-model API test found the expected citations for five paraphrases and abstained on five restricted or unsupported examples. A combined saved run returned the −7.0 percentage-point delivery change and semantically matched WH-003. A mocked API and worker test confirmed excluded revisions and restricted documents did not enter passage embedding.
- With warmed passage vectors, 30 in-process CPU API calls across five distinct paraphrases measured **3.68 ms median** and **5.25 ms p95** including query encoding. These are initial fixture measurements. The detailed timing record is `.opspilot-runtime/bge-policy-smoke.json`.
- The first semantic verification passed **39 tests** with the model test enabled. Five live PostgreSQL checks were skipped. The frontend build and offline lock check passed. [Reproduce semantic search](docs/SETUP_GUIDE.md#semantic-policy-search)

## pgvector and retrieval evaluation

- Added the optional PostgreSQL vector publisher, reversible policy schema, and exact cosine reader. Publication is transactional. The reader checks the model and manifest fingerprint, uses the demo identity's read-only login, and filters by grants and date before ranking. The browser workflow still defaults to the fixture path. Compose configuration validation confirmed the versioned pgvector image and a loopback-only service.
- On the 24-question pilot, BGE-small returned **11 of 12** expected versioned citations compared with **5 of 12** using phrase matching. Both modes abstained on all **12** negative examples. The semantic miss was R04, a procurement question worded as a manager sign-off and vendor quotation. The ranking settings were left unchanged after this evaluation.
- With the cached-model test enabled, **42 tests passed** and the frontend built successfully. Seven live database tests were skipped while Colima was stopped. The two vector tests cover repeatable publication, database privilege enforcement, effective-date boundaries, and citation parity. [Local pgvector instructions](docs/SETUP_GUIDE.md#pgvector-policy-search)

## Expanded policy corpus evidence

- Added ten synthetic Markdown revisions with two sections each, yielding 27 citable sections across 17 revisions. Section lookup reuses the revision grants and requires one unambiguous match. Tests checked section offsets, the inventory recount rule changing from three units to two on 15 December 2025, saved section lookup through the workflow, and denied customer-export access.
- Added 12 cases to the original 24-question policy benchmark. On the expanded corpus and questions, semantic mode returned **19 of 20** expected citations and phrase mode returned **15 of 20**. Both abstained on all **16** negative cases. The remaining semantic miss was the R04 procurement paraphrase. Narrow topic rules separated meals from mileage and purchase approval from supplier registration. The semantic score and margin cutoffs stayed unchanged.
- The model-enabled suite passed **43 tests**. Seven live database tests were skipped because the Colima profile was stopped. The full vector corpus still needs live publication and verification in PostgreSQL.

## Policy retrieval holdout evidence

- Added a separate 16-question holdout with ten expected citations and six expected abstentions. The development set remains unchanged. The score and margin settings were kept fixed during the holdout. The evaluator reports exact citation precision and whether the expected revision and section appeared among the five authorized semantic candidates.
- With the cached BGE-small model, the correct section appeared in the top five for **10 of 10** answerable holdout requests and **19 of 20** answerable development requests. The final semantic answer returned **8 of 10** expected holdout citations and abstained on all **6** negative questions. Precision was **8 of 9** returned citations. H03 returned a neighboring inventory section and H06 missed the lost-parcel evidence clause. The phrase baseline returned **2 of 10** expected holdout citations and abstained on all six negative questions.
- In the browser, INV-001 §2.1 showed the two-unit threshold for the current demo date and the three-unit threshold for 14 December 2025. The historical citation reopened after reload. The East-only analyst could not retrieve the restricted export clause. [Evaluation command](docs/SETUP_GUIDE.md#policy-retrieval-benchmarks)
- The model-enabled suite passed **44 tests**, and the frontend built successfully. Seven live database tests remained skipped because the Colima profile was stopped.

## Clause selection evidence

- Added section-specific topic matching for inventory recount records and lost-parcel evidence and follow-up. These terms route recognized paraphrases through the saved investigation workflow. Access and effective dates still apply before section selection. A question that matches both lost-parcel clauses returns no citation. BGE-small scoring and answer cutoffs stayed unchanged.
- The original holdout now serves as a regression set. Both prior misses were corrected and all **10 of 10** expected citations and **6 of 6** expected abstentions passed. The fresh, separate 16-question holdout found **10 of 10** relevant clauses in the top five, returned **9 of 10** expected citations, and passed **6 of 6** negative questions. All nine returned citations were correct. The remaining miss, S09, asked which paperwork to submit for a mileage claim. The 36-question development set remained at **19 of 20** expected citations and **16 of 16** expected abstentions. [Evaluation command](docs/SETUP_GUIDE.md#policy-retrieval-benchmarks)
- The policy manifest changed. Republish the vectors before using an existing pgvector index. Live verification still requires the OpsPilot Colima profile to be started from macOS Terminal.
- The model-enabled suite passed **45 tests** and the frontend build succeeded. Seven live database tests were skipped.

## Simulated purchase approval evidence

- Added the purchases API and workspace panel with separate analyst and East Hub manager views. The first implementation uses a structured proposal form and the local SQLite journal. Every review refers to the immutable proposal and its hash, the saved policy, and a 24-hour deadline. The East manager can review only East proposals and has no submission authority.
- The worker reads a persisted approval, rechecks the reviewer, requester, scope, policy, and expiry, then commits one simulated receipt and its audit event in the same transaction. Tests covered simultaneous approvals, retries, wrong hub, self-review denial, missing quotes, rejection, expiration, policy drift, restart, and a rolled-back audit write.
- In the browser, a SGD 2,500 proposal required a synthetic quote, appeared in the manager's queue, and produced one receipt that the requester reopened after reload. The model-enabled suite passed **49 tests** and the frontend build succeeded. Seven live database tests were skipped with Colima stopped. [Purchase demo](README.md#two-minute-walkthrough)
- The first simulation used an in-process SQLite worker.
- The current worker resumes the same LangGraph from the SQLite review row, which serves as the durable approval checkpoint. It launches the fixed simulator-only MCP child process over stdio using SDK 1.30.0. The child rechecks the approval and commits the receipt and audit entry atomically. No separate LangGraph checkpoint store is used for this fixture workflow. [Official MCP Python SDK](https://pypi.org/project/mcp/1.30.0/)
- Tests exercised the real stdio tool with an unapproved proposal, wrong hash, changed reviewer, and lost reply after commit. Retries returned the existing receipt. The model-enabled suite passed **51 tests**, and the frontend and offline lock checks passed. Seven live PostgreSQL tests remain skipped while Colima is stopped.

## Delivery evaluation evidence

- Added a versioned fixture comparison for eight documented delivery cases. The direct and graph modes each passed **8 of 8**. The evaluator checked the reported counts and scope, insufficient-data outcomes, no SQL for clarification or scope denial, and one read for valid comparisons. Its timings measure the in-process fixture and graph paths. [Evaluation command](docs/SETUP_GUIDE.md#verify-locally)
- Added opt-in local JSONL records for saved delivery runs with outcome, elapsed worker time, and stage offsets. The integration tests verify the record schema and owner-only file permissions, and cover E36 by making the file unavailable while the saved run and its events complete. [Enable local timings](docs/SETUP_GUIDE.md#local-workflow-timings)
- With the local embedding check enabled, **53 tests passed** and seven live PostgreSQL checks were skipped. The frontend build and offline dependency lock check passed.

## Local workflow evaluation and diagnostic evidence

**2 December 2026.** Checked `colima status opspilot-dev` and probed the server version in `colima-opspilot-dev`. The profile was stopped and its Docker socket was absent. Continued with the checked-in synthetic fixtures, installed dependencies, and cached BGE-small files. The API checks ran in-process with a disposable SQLite journal and the simulator ran over MCP stdio. This session required no downloads or cloud services.

| Check | Verified result |
|---|---|
| Delivery fixture baseline | **8/8 direct, 8/8 LangGraph** with exact counts, query scope, and read counts. |
| Policy workflows | **5/5 fixture, 5/5 cached BGE-small on CPU.** Checked effective dates, historical and current meal cap citations, unsupported customs abstention, combined delivery and escalation evidence, and a paraphrase that exercises semantic retrieval. |
| Simulated purchase workflows | **5/5 in each run.** Checked approval and receipt replay, missing fields, missing quote, requester denial, and expiry with exactly one expiration audit entry. The approved case had one durable effect. |
| Cached retrieval benchmarks | Development **19/20 citations, 16/16 abstentions**. Original regression **10/10 citations, 6/6 abstentions**. Fresh holdout **9/10 citations, 6/6 abstentions**, with **10/10** expected sections in the top five. R04 and S09 remain misses. Case sets and retrieval rules stayed fixed. |
| Automated regression | **56 passed, 7 skipped** with the cached embedding test enabled. The skips were five live PostgreSQL checks and two live pgvector checks. Frontend production build and `uv --no-cache lock --check --offline` passed. |

- The workflow grader uses the existing combined delivery and policy path as W01. The planned E13 capacity query remains open. For E11 the grader checks the policy evidence for the cap. For E22 it checks the quote-required message and zero persisted proposals. The planned compliance verdict and citation on the validation response remain open. [Evaluation coverage](docs/EVALUATION_STRATEGY.md#policy-and-purchase-workflow-checks)
- Verified that saved policy lookup and review attempts produce timing offsets, the JSONL file has mode `0600`, and records omit excerpts, purchase details, and approval hashes. An unavailable metrics sink produced a generic warning while the simulated purchase still saved its receipt. Review timings measure active worker attempts after a decision or expiry. [Local timing setup](docs/SETUP_GUIDE.md#local-workflow-timings)
- Both evaluation modes passed with a Python socket guard in the evaluator process. The guard observed zero outbound socket or DNS attempts and one loopback IPv6 capability probe from urllib3. The runner denied applying a nested macOS network sandbox for the process-wide offline smoke in this session. [Reproduce the workflow evaluations](docs/SETUP_GUIDE.md#verify-locally)

## Fixture release and desktop verification

**2 December 2026, continuation.** Tried starting the previously approved existing `opspilot-dev` profile with `--activate=false`. The runner blocked writes to its Colima configuration. A separate read-only probe confirmed the runner also denies the Lima boot-session query. The profile remained stopped, so live publication and database tests are pending.

- Added CSV and printable HTML for completed delivery comparisons. Tests verify authorized facts, denied cross-identity requests, policy redaction, and concealment after hub or organization access changes. History excludes a run after its scope is revoked, and an open event stream closes when the fixture actor loses access. The API requires a loopback peer and rejects external browser origins.
- The E11 grader checks the cited SGD 120 cap and rejects the SGD 130 amount as above cap. The historical test covers a one-cent boundary using the older SGD 100 cap. E22 returns a PROC-001 v1 §3.2 citation with the missing-quote validation and saves no proposal. E13 returns the East Hub reading of **120 / 100** on 15 December 2025 with the applicable WH-003 v1 §4 **110%** clause. Capacity uses a bounded SQLite query over one dated synthetic observation.
- The JSONL diagnostics now retain the model name and input/output token counts after a validated Ollama reply. Stub tests cover confirmation, clarification, timeout fallback, and a denied request that invokes no model. After loopback permission was granted, cached Qwen3 4B on CPU confirmed the canonical result of **−7.0 pp**. The worker logged **172 input tokens**, **11 output tokens**, and **4,638.41 ms** of processing for that cold run. [Earlier CPU evidence](#on-device-model-evidence)
- `sh scripts/verify-local.sh --cached-model` passed **61 tests**, with **7 live database checks skipped**. The offline lockfile check and production frontend build passed. Delivery passed **8/8** in both paths. In both fixture and cached BGE modes the workflow grader passed **6/6 policy** and **5/5 purchase** cases. The cached retrieval development, original regression, and fresh holdout results reproduced the prior citation and abstention counts. R04 and S09 remain misses.
- Added a repeatable verifier, API examples, a demo script, and a case study. With loopback permission, Playwright reached both local servers and Chrome aborted before the assertions. In the in-app browser, reopened the saved delivery run after reload, downloaded both reports, and checked the file contents. The browser also showed the East capacity and escalation rule, the meal-cap verdict, and the missing-quote citation. The process-wide offline invocation was blocked by the nested sandbox restriction. This session used cached dependencies and models and incurred **$0 in cloud service fees**. [Verification commands](docs/SETUP_GUIDE.md#verify-locally) · [API examples](docs/API_EXAMPLES.md) · [Case study](docs/PORTFOLIO_CASE_STUDY.md)
- The user then completed both desktop checks in macOS Terminal on 2 December 2026. Playwright's saved result at 22:57 Singapore time shows `passed` with no failed tests for the updated regression, which includes both downloads. Completion of the process-wide offline smoke is user-reported. The dedicated Colima Docker socket was still absent when checked. [Browser regression](docs/SETUP_GUIDE.md#browser-regression) · [Offline smoke](docs/SETUP_GUIDE.md#verify-locally)

## Live pgvector release verification

**2 December 2026.** The first attempt reached the dedicated Colima profile, but `--pull never` blocked startup because the pinned image was absent. Running subsequent commands separately lost the database and Python settings. The approved retry pulled `pgvector/pgvector:0.8.7-pg18-bookworm` and ran setup and verification in one shell against the isolated `opspilot-vectors` project on loopback port 55433. [Database runbook](docs/SETUP_GUIDE.md#pgvector-policy-search)

- PostgreSQL 18.7 with pgvector 0.8.7 seeded **2,004** synthetic delivery rows and published **27** policy vectors. All **7 live tests** passed, covering scoped reads, denied database privileges, effective dates, repeatable seeding and publication, and citation parity. The full suite with cached embeddings and both database flags enabled passed **68 tests** with zero skips.
- Live pgvector and cached in-process BGE returned identical findings and ordered top-five candidate lists across all **68 policy evaluation cases**. The development set returned **19/20** expected citations and **16/16** expected abstentions. The original regression returned **10/10** citations and **6/6** abstentions. The fresh holdout returned **9/10** citations and **6/6** abstentions, with the expected clause in the top five for **10/10** answerable cases. R04 and S09 remain retrieval misses in both modes. Every returned citation was correct.
- Stopped the test database after verification and retained its dedicated volume for reruns.

## Portfolio documentation verification

**7 December 2026.** The documentation review used the implementation at `2f242d3`. The cached-model verifier passed 61 Python tests and skipped the seven opt-in live database tests. The lockfile check and frontend build passed. Both delivery paths passed 8/8. In each policy mode, 6/6 policy and 5/5 purchase workflow cases passed. The cached CPU retrieval results reproduced the development, original regression and fresh holdout counts above.

On the same fresh 16-question holdout, the deterministic matcher returned 5/10 expected citations and correctly abstained on 6/6 negative cases. Cached semantic search returned 9/10 and abstained on 6/6 negatives. The expected clause ranked in the top five for 10/10 answerable questions. [Benchmark commands](docs/SETUP_GUIDE.md#policy-retrieval-benchmarks)

The four README screenshots came from a running local Vite and FastAPI fixture session with a disposable SQLite journal. The purchase screen followed a submission by the East analyst, a decision under the East manager identity and a receipt from the local simulator. The live PostgreSQL, pgvector and Ollama measurements remain the dated release evidence above. [Workflow screenshots](README.md#four-workflows-in-the-running-app)

## Linux lab phase 1

**7 December 2026.** The user approved the fixture deployment in the existing Ubuntu guest. Read-only inspection confirmed Ubuntu 24.04.5 ARM64, 2 vCPUs, 3.8 GiB usable memory, and 16 GiB free. The existing home-lab API and NGINX occupied ports 8000 and 80. OpsPilot uses a separate Uvicorn service on loopback port 18080 and a dedicated NGINX process on loopback port 18088. A tunnel-only SSH account can forward the OpsPilot port. The existing API and NGINX kept their process IDs and returned HTTP 200 after deployment.

- Built the published application's fixture source on guest ARM64 using Python 3.13.18, uv 0.13.7, and Node 26.13.0. The locked verifier passed **54** Python tests and skipped **14** optional tests. The lock check and frontend build passed. The graders recorded **8/8** delivery cases per path, **6/6** policy workflows, and **5/5** purchase workflows.
- Exercised all four workflows in a browser through the SSH forward. Independently checked Host and Origin denial, scoped history, stream and report access, and event replay after a saved event ID. A controlled API restart returned the expected tunneled health response in **0.94 s** in one observed run, with the prior investigation, events, and simulation receipt intact. This is a single lab observation.
- Confirmed direct access on the guest network interface failed and the SSH account could neither run a shell command nor forward the unrelated API port. The dedicated journal directory and file had modes 0700 and 0600. PostgreSQL, Ollama, monitoring, and infrastructure diagnostics remain later milestones. [Linux setup and rollback](docs/LINUX_DEPLOYMENT.md)

## Linux lab phase 2

**7 December 2026.** Verified that macOS forwards a loopback port to the guest's loopback NGINX endpoint. Ubuntu's OpsPilot proxy and API listen only on loopback. The SSH account can forward only to the OpsPilot proxy. The guest's existing SSH and home-lab web listeners retain their original scope. UFW was inactive. The review required no firewall or service-configuration changes.

A controlled reboot produced a new boot ID. OpsPilot and both existing lab services started again, and the Mac tunnel was reestablished. Verified direct access denial for both OpsPilot guest ports, SSH command and direct-API forwarding denial, rejected Host and Origin values, scoped investigation, stream and report access, and replay from the last event ID. The saved investigation, event sequence, and approval receipts matched the pre-reboot snapshot. This was a single scheduled reboot with fixture data. [Networking guide and checks](docs/LINUX_NETWORKING.md)

## Linux lab phase 3

**7 December 2026.** Added a dedicated native PostgreSQL 18.7 and pgvector 0.8.7 cluster on guest loopback port 55433. The existing bootstrap seeded 2,004 synthetic shipment rows and published 27 policy vectors with the cached BGE model on Ubuntu ARM64. The API reads through scoped credentials. The setup role's login is disabled in normal operation. Cut over to a separate release and retained the fixture release and original environment for rollback.

- The full suite passed **68/68** tests, including all **7/7** live database cases. Ubuntu pgvector reproduced expected citation counts of **19/20** for development, **10/10** for the original regression set, and **9/10** for the fresh holdout. Each set's expected abstentions passed, at **16/16**, **6/6**, and **6/6**. The fresh holdout's correct clause reached the top five on **10/10** answerable questions. R04 and S09 remained the recorded misses.
- Verified the PostgreSQL dump by restoring it into a separate manual cluster, comparing shipment and vector contents, and checking East-only read access. The restored cluster is stopped. A separate consistent SQLite backup and restore passed integrity and foreign key checks and preserved the four runs, 25 events, and one receipt recorded at backup time.
- The running browser demo showed PostgreSQL-backed delivery counts, a semantic policy citation, the capacity reading, and the saved receipt. The guest-facing database port rejected a connection. Both pre-existing lab services still returned HTTP 200. [Ubuntu database and recovery guide](docs/LINUX_DATABASE.md)

## Linux lab phase 4

**7 December 2026.** Added and installed Ubuntu commands for health checks, named backups, isolated restore verification, release switching, and rollback. The health check exercises delivery and policy through the running proxy. Deployment checks root ownership and file modes before switching. The script rejected writable uv lock files in the older releases, and their permissions were tightened before retrying.

- A new PostgreSQL and SQLite backup and the retained Phase 3 set both passed restore verification. A changed copy failed checksum verification, and a repeated backup label was refused.
- A missing release failed preflight. Repeating the active PostgreSQL release kept its API PID. Switched to the prior fixture release and rolled back to the PostgreSQL release using the commands. The scoped journal history matched across both switches. In the browser, the earlier policy result and simulated receipt reopened. The existing lab API and NGINX remained active.
- Backups run on demand. Phase 6 separately measured automatic recovery from a forced process termination. An injected release startup failure remains a separate exercise. [Operations runbook](docs/LINUX_OPERATIONS.md)

## Linux lab phase 5

**7 December 2026.** Installed native Prometheus, Node Exporter, and Grafana OSS in Ubuntu. Added opt-in aggregate API and workflow metrics, including bounded stage timings and a scoped PostgreSQL probe. All monitoring services listen on guest loopback. Extended the existing tunnel account to the Grafana Viewer endpoint. Prometheus and the exporter remain guest-only. Applied 30-second sampling and a three-day time limit plus a 256 MB limit for stored Prometheus blocks.

- Ubuntu passed **63** tests and skipped **7** opt-in live database tests. Both scrape targets were up and live Prometheus accepted all **30** dashboard expressions. Exercised database reads, semantic retrieval, a scope denial and a simulated approval. Verified that the scrape omitted their request text, SQL and identifiers. The app proxy returned 404 for the raw metrics path.
- All five dashboards were provisioned. The browser displayed live Ubuntu and database data. Direct guest access to all three monitoring ports failed. Both home-lab services still returned HTTP 200.
- The VM initially lagged the Mac by about 51 minutes. Restarted the existing time-sync service and verified agreement before the browser check. The guest had about 2.8 GiB available and no swap after setup and browser verification. Ollama stayed off, and alert rules evaluate locally. [Monitoring guide](docs/LINUX_MONITORING.md)

## Linux lab phase 6

**7 December 2026.** Rehearsed service failure and recovery on disposable loopback listeners using a separate FastAPI unit, Prometheus process, PostgreSQL restore cluster, and SQLite journal. Set draft demo objectives for availability, latency, workflow recovery and local restore. No application logic changed for the drills.

- The API recovered in **3.45 s** after termination. The same investigation completed in **30.05 s**. SSE replay preserved the event sequence and the simulated purchase kept one receipt.
- Scoped delivery failed with HTTP 503 during the database outage and worked **2.30 s** after starting the restore cluster. Missing, malformed and slow model responses fell back to the same deterministic evidence in three synthetic tests. The delivery probe passed **30/30** on direct loopback with p95 **12 ms**.
- The API served its scoped query during the monitoring outage. Six alert-rule assertions passed. A disposable database and journal restore verified data, scope and the saved receipt in **1.17 s**. The regular OpsPilot API, NGINX and monitoring were healthy after cleanup.

[Recorded drills and incident runbook](docs/LINUX_RELIABILITY.md) · [Deterministic alert rule checks](deploy/linux/monitoring/tests/reliability-alerts.yml)

## Linux lab phase 7

**7 December 2026.** Added an opt-in AIOps branch to the existing LangGraph. A private administrator token enables the API independently of fixture business identities. Fixed read-only Prometheus queries and bounded failure-code reads support ten topics. The journal keeps evidence and omits raw question text and the credential.

- Ubuntu verification exercised all ten example questions. The isolated API read the standing lab's PostgreSQL and host metrics, then a disposable collector measured the test API process. The same API returned a recorded scope-denial cause, detected a process start-time change, and reopened saved evidence across restart. Low sample counts and disabled inference limited several answers. The in-app browser denied a request with no administrator token.
- The local Python suite passed **77** tests and skipped **14** optional database or cached-model checks. After **25** synthetic delivery requests, the current p95 became available while the preceding window still lacked enough samples.
- Changes are local. The existing lab release was kept running and Phase 7 is available in an opt-in private process. The separate infrastructure MCP server and React System Health workspace are later milestones. [AIOps implementation and setup](docs/LINUX_AIOPS.md)

## Phase 0 commands for review

Run these read-only checks from the project root after an environment change. The Docker daemon probe targets the default Colima socket with a blank Docker config and prints only the server version. Use the intended profile's socket for a different local profile.

```sh
pwd
rg --files -g '*.md' docs | sort
git --version
uname -m
mise --version
python3 -IBS -c 'import platform, sys; print(sys.version.split()[0], platform.machine())'
uv --version
node -p 'process.version + " " + process.arch'
command -v ollama || printf '%s\n' 'Ollama is not on PATH. Fixture mode can start here.'
env npm_config_userconfig=/dev/null npm_config_globalconfig=/var/empty/npm-audit-global.conf npm_config_cache=/var/empty npm_config_logs_max=0 npm_config_update_notifier=false npm --version
colima version
DOCKER_CONFIG=/var/empty docker --version
DOCKER_CONFIG=/var/empty docker-compose version
psql --version
if [ -S "$HOME/.colima/default/docker.sock" ]; then
  env -u DOCKER_CONTEXT -u DOCKER_HOST DOCKER_CONFIG=/var/empty docker --host "unix://$HOME/.colima/default/docker.sock" version --format '{{.Server.Version}}'
else
  printf '%s\n' 'No socket at the default Colima Docker path.'
fi
```

Proposed state-changing command **only after separate service-start approval**, and only for a new dedicated profile after confirming the profile name is available:

```sh
colima start opspilot-dev --vm-type vz --cpus 4 --memory 4 --runtime docker --activate=false
docker --context colima-opspilot-dev version --format '{{.Server.Version}}'
```

Run these commands in a normal macOS Terminal. See the [PostgreSQL setup](docs/SETUP_GUIDE.md#postgresql-delivery-reader) for database initialization after the daemon answers. Update the milestone table and remaining approvals after every work session. Keep a dated log of selected decisions, evidence links, and any limits encountered.
