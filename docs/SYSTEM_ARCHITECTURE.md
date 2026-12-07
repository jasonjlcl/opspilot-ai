# System architecture

The diagrams below describe the **original target architecture**. The running demo keeps its journal in SQLite, uses fixed SQL and enables PostgreSQL, vector search and local inference independently. [Current architecture diagram](../README.md#how-the-workspace-works)

**Decision:** A modular monolith with one LangGraph graph and a small set of capability-scoped tools. Use one codebase on the Mac. The frontend, API, model, and embedding runtime execute locally. Bind exposed services to loopback and reserve Colima for PostgreSQL/pgvector.

## System context

```mermaid
flowchart LR
  User["Analyst, Manager or Administrator"] --> Web["React application"]
  Web <-->|"JSON requests and SSE"| API["FastAPI modular monolith"]
  API <--> IdP["Optional local OIDC test issuer, phase 6"]
  API --> Graph["Single LangGraph orchestrator"]
  Graph --> Provider["Fixture model or native Ollama"]
  Graph --> Tools["Scoped SQL, knowledge and workflow tools"]
  Tools --> PG[("PostgreSQL and pgvector")]
  Tools --> MCP["One simulated MCP server"]
  API --> PG
  API -.-> Trace["Local logs and run metrics"]
```

## Server components and responsibility

```mermaid
flowchart TD
  Routes["FastAPI routers and SSE transport"] --> Access["Identity, RBAC and input validation"]
  Access --> Runs["Run, approval and audit service"]
  Runs --> Store["Repositories, outbox and event journal"]
  Runs --> Worker["Workflow executor"]
  Worker --> Graph["LangGraph state machine"]
  Graph --> Registry["Tool registry and capability checks"]
  Registry --> SQL["SQL validator and read-only adapter"]
  Registry --> RAG["Knowledge retrieval and citations"]
  Registry --> Calc["Deterministic analytics and report assembly"]
  Registry --> MCP["Simulated MCP client and action policy"]
  Graph --> Models["Model interface, fixtures and native Ollama"]
  SQL --> PG[("PostgreSQL")]
  RAG --> PG
  MCP --> Store
  Store --> PG
```

FastAPI routers handle authentication, authorization, request schemas, and response formats. Application services own business decisions, runs, approvals, and transactions. The executor invokes LangGraph after claiming a job. Repositories own SQL persistence. Tools own domain contracts and are callable from unit tests. The reporting code can use verified facts without processing arbitrary model output. Start with one route module per domain and add an abstraction only when a second real use requires it.

## Local development

```mermaid
flowchart LR
  Browser["Browser"] --> UI["Vite on 127.0.0.1:5173"]
  UI -->|"same-origin dev proxy"| API["FastAPI on 127.0.0.1:8000"]
  API --> Local["One in-process job executor, two active slots"]
  Local --> Sim["Configured local MCP stdio server, phase 4"]
  API --> DB[("Colima PostgreSQL ARM64 at localhost:55432")]
  Local --> DB
  Local --> Model["Ollama on 127.0.0.1:11434 or fixtures"]
  Local --> Embed["Cached embedding model, CPU"]
  API -.-> Telemetry["Local run metrics and structured logs"]
  Docs["Synthetic Markdown fixtures and reports"] --> Local
```

Run one Uvicorn worker locally, with an executor tied to application lifespan and recoverable PostgreSQL jobs as soon as the async workflow lands. Allocate **4 vCPU / 4 GiB** for Colima and increase to 6 GiB only if measurements justify it. Use an ARM64 PostgreSQL 18 image with a named volume. A published starting pgvector image is `0.8.5-pg18-bookworm`. Keep DB, API, model, and UI ports loopback-bound. Run native Ollama on macOS for Apple Silicon acceleration. Use one generation slot and one loaded chat model. Small CPU embedding queries can run alongside a chat call, while larger indexing and browser test runs get separate time slots. [Colima configuration](https://www.colima.run/docs/configuration/) · [pgvector image manifests](https://hub.docker.com/r/pgvector/pgvector/tags?name=pg18) · [Ollama on macOS](https://docs.ollama.com/macos)

## Local portfolio deployment

```mermaid
flowchart LR
  Browser["Browser on the same Mac"] --> Demo["Built React SPA and FastAPI on loopback"]
  Demo --> Worker["In-process executor and job recovery"]
  Worker --> DB[("Colima PostgreSQL, jobs and checkpoints")]
  Worker --> Inference["Native Ollama or fixture model"]
  Worker --> Files["Local synthetic documents and reports"]
  Worker --> Logs["Sanitized local metrics"]
  Verifier["Local test and build commands"] --> Demo
```

Serve the built SPA and API from one local origin for the demo. Bundle charts, fonts, and UI assets locally. PostgreSQL holds the run, job, decisions, and events. Commit a run or decision and its runnable job in one DB transaction. The executor polls PostgreSQL, claims jobs with a lease and a monotonic fence, and reconciles expired claims on startup. Prevent duplicate effects with the job fence and unique effect key. Keep one active generation and at most two executor slots. Local ingestion and evaluations run as finite CLI jobs using the same contracts.

During earlier development, use the local Vite proxy, fixture identity, a separate test database, and the deterministic model. For the offline smoke test, use cached dependencies and model assets, a loopback-only app configuration, and an egress-denying test adapter that catches attempts to contact any other address. Record both fixture and on-device results. Keep inference, embeddings, traces, fixtures, evaluation artifacts, and browser checks on the Mac. Use local test/build commands as the release gate.

## API, data flow, and SSE

| Endpoint or interaction | Planned contract |
|---|---|
| `POST /api/v1/runs` | Validate principal, question, and idempotency key. Store run and job atomically and return 202 with run ID and event URL. An identical retry returns the same run. A changed request with the same key returns 409. |
| `GET /api/v1/runs/{id}` | Scoped run snapshot with state version, actual outputs/evidence, and latest event cursor. |
| `GET /api/v1/runs/{id}/events` | Same-origin authenticated SSE. Each committed event has a per-run monotonic ID, type, timestamp, and safe payload. Accept `Last-Event-ID` or an initial cursor. Reauthorize each reconnection. |
| `POST /api/v1/approvals/{id}/decision` | Versioned approve/reject with reason and idempotency. Authorize against stored proposal, expiry, and actor scope. Store decision and resume job in one transaction. |
| `GET /api/v1/documents/{id}/versions/{version}` | Authorize before returning excerpt/version. Link verified citation IDs to this route. |
| `GET /api/v1/runs/{id}/report` | Reauthorize the run and its referenced evidence. Return safe report data or export. |

```mermaid
flowchart LR
  Q["Question and scoped identity"] --> Run["Create durable run and job"]
  Run --> Step["Graph loads schema and selects permitted tool"]
  Step --> Typed["Validated query or retrieval result"]
  Typed --> Fact["Canonical facts, citations and chart series"]
  Fact --> Journal["Persist result and append public events"]
  Journal --> SSE["Replay and stream from event cursor"]
  SSE --> UI["Render status, evidence and final result"]
```

Stream safe events such as `run.queued`, `step.started`, `step.completed`, `approval.required`, `result.ready`, and `run.failed`. Open the stream after authorization and keep a heartbeat roughly every 15 seconds. Release database connections between polls. A paused run releases its executor slot and the browser may close its stream and reconnect after a decision. Send a refresh/snapshot instruction if event retention makes a cursor too old. When a connection drops, execution and persisted state continue independently. If access is revoked, close an open stream at the next authorization check and enforce authorization on further reads. Never stream raw provider tokens or private reasoning. Use native `EventSourceResponse` if the selected FastAPI pin includes it, then validate the Vite proxy, disconnects, and cursor replay. [FastAPI SSE documentation and version floor](https://fastapi.tiangolo.com/tutorial/server-sent-events/)

## Agent execution, authorization, failure, and telemetry

```mermaid
flowchart LR
  Validate["Validate intent and scope"] --> Allow["Capability filter"]
  Allow --> Run["Bounded tools"]
  Run -->|"read result"| Evidence["Evidence assembly"]
  Run -->|"write proposal"| Pause["Persist and interrupt"]
  Pause --> Decision["Authorized approval decision"]
  Decision --> Check["Revalidate revision and policy"]
  Check --> Evidence
  Run --> Error["Classified failure"]
```

```mermaid
flowchart LR
  IdP["OIDC issuer or loopback fixture identity"] --> Principal["Server principal and scoped roles"]
  Principal --> API["Route and resource authorization"]
  API --> Tool["Intent and tool authorization"]
  Tool --> Data["Database views and scoped repositories"]
  API --> Approval["Approval scope and self-approval check"]
  Approval --> Commit["Recheck decision and scope at commit"]
```

```mermaid
flowchart TD
  Failure["Failure or timeout"] --> Classify["Map reason and check remaining budget"]
  Classify -->|"transient and safe"| Retry["Bounded retry with jitter"]
  Classify -->|"missing evidence"| Safe["Clarification or partial result"]
  Classify -->|"denial or exhausted"| Terminal["Persist terminal error and audit outcome"]
  Retry --> Outcome["Resume or complete the run"]
  Safe --> Journal["Public status event and safe message"]
  Terminal --> Journal
```

```mermaid
flowchart LR
  API["API and SSE lifecycle"] --> Span["Trace and correlated span metadata"]
  Graph["Model, retrieval, tools and approvals"] --> Span
  Span --> Redact["Allowlisted attributes and redaction"]
  Redact -.-> LocalMetrics["PostgreSQL metrics and local structured logs"]
  API --> Audit[("Authoritative audit and event ledger")]
  Graph --> Audit
```

Graph checkpoints record serializable state and a stable `thread_id` per run. Journal and approval decisions remain application records. The browser presents from committed events and canonical evidence. Model and tool failures map to stable codes such as `MODEL_BUSY`, `MODEL_OUTPUT_INVALID`, `SQL_POLICY_DENIED`, `TOOL_TIMEOUT`, and `EVIDENCE_MISSING`. Before opening SSE, return structured HTTP errors. After opening it, publish a typed safe terminal event if the run fails. Local metrics and diagnostic logs are best-effort. Audit of governed effects is transactional. See [graph design](AGENT_DESIGN.md), [security](SECURITY_DESIGN.md), and [evaluation instrumentation](EVALUATION_STRATEGY.md).

## Technology assessment

Difficulty estimates assume experience with the user's listed stack. “MVP” describes the first vertical slice and its gate. Planned versions are chosen and locked during implementation.

| Technology | Role, rationale, and placement | MVP | Alternative and trade-off | Learning |
|---|---|---|---|---|
| React | Component UI and evidence rendering in browser | Yes | Vanilla UI is possible. React suits shared stateful views. | Low |
| Vite | Native dev server and web asset build | Yes | Next.js adds a second server runtime and features the single-origin SPA does not need. | Low |
| TypeScript | Browser contracts and typed event handling | Yes | JavaScript lowers friction at the cost of drift between API and UI. | Low |
| Tailwind CSS | Layout and consistent component styling | Yes, small set | CSS modules offer clearer isolation for teams that prefer authored CSS. | Low |
| shadcn/ui | Source-owned accessible primitives for forms, dialogs, and tables | Later, as needed | Native controls or Radix primitives directly. Keep generated component surface small and review accessibility. | Low–medium |
| Python / FastAPI | Native transport, authentication hooks, and dependency injection | Yes | Express would add a second backend language for ML-oriented code. | Low |
| Pydantic v2 | Strict API, run output, tool argument, and evidence schemas | Yes | Dataclasses need separate validation at trust boundaries. | Low–medium |
| LangGraph | Conditional workflow, persistence, and interrupts | Yes by gate, after baseline | A function router is the baseline and may remain simpler for the single-tool path. | High |
| Native Ollama and Qwen3 4B Q4 | On-device schema-guided intent and candidate generation | Deterministic fixture first, then one on-device smoke run | MLX is a viable later runtime. A larger model can improve accuracy at higher unified-memory and latency cost. | Medium |
| PostgreSQL 18 | Relational fixtures, run state, roles, audit, and approved views | Yes | SQLite is easy for unit fixtures and lacks parity for query constraints and pgvector. | Medium |
| SQLAlchemy + psycopg 3 | Repositories, pooled connections, bound parameters, unit-of-work boundaries | Yes | Direct psycopg is fine for read-only SQL. Use SQLAlchemy Core-style execution for the analytical adapter; use ORM sparingly for app records. | Medium |
| Alembic | Versioned relational migrations and schema review | Yes | Manual SQL files are simple but need their own deployment ledger. | Medium |
| pgvector | Store and query exact vectors in the same DB | Phase 3 | FAISS adds separate synchronization and access-filter concerns. | Medium |
| Sentence Transformers and BGE-small | CPU embeddings from a pinned local model directory | Phase 3 | Keyword retrieval is a useful baseline. A larger encoder can consume more memory and take longer to index. | Medium |
| MCP Python SDK | Client/server protocol for the isolated simulated connector | Phase 4 | Direct calls are simpler for core SQL and RAG. MCP is valuable to learn at one real boundary. | High |
| SQLGlot | Parse and normalize a narrow PostgreSQL query grammar | Yes | Fixed SQL templates are simpler and serve as the baseline. PostgreSQL privileges remain a separate boundary. | High |
| Pandas / NumPy | Later summaries and typed numeric analysis over bounded results | Optional | Python Decimal and small built-in aggregations are sufficient in MVP. DataFrames add copies and types to manage. | Medium |
| Plotly | Interactive chart of verified facts, with table and text alternative | Yes, one chart | A small native chart is leaner. Plotly is useful for later analysis. Load on demand. | Low–medium |
| SSE | One-way browser progress and replay, while REST handles commands | Yes by gate | Polling is a fallback. WebSockets add lifecycle work and bidirectional state. | Medium |
| Local identity and optional OIDC | Loopback fixture identities for role tests. Optional local Keycloak profile for signed OIDC sessions. | Scoped fixture identity | A local issuer adds a JVM service and resource cost. Run it only for the authentication exercise. | Medium–high |
| RBAC | Route, data, and tool authorization with explicit scope | Yes, policy from phase 1 | Attribute-based rules may help later. Three roles plus explicit boundaries meet this project. | Medium |
| Local metrics and logging | Correlate timings, tokens, failures, and evidence IDs in PostgreSQL and redacted local logs | Basic run records in MVP, evaluation dashboard in phase 5 | An OpenTelemetry console exporter is a later local exercise if needed. | Medium |
| uv / npm | Python and JS lockfiles and reproducible project environments | Yes | pip-tools and pnpm are viable. Keep the existing runtime managers. | Low |
| Colima / Docker Compose | ARM64 local PostgreSQL VM and repeatable service config | Yes | Native DB avoids VM overhead but reduces parity and isolation. | Low–medium |
| Pytest | Unit, privilege, fixture integration, and eval runner checks | Yes | unittest is sufficient but less convenient for fixture composition. | Low |
| Vitest / Playwright | Quick UI unit tests and a small user-level browser suite | Yes | Browser checks alone are slower and less precise for state reducers. | Medium |
| Local test and build scripts | Run Pytest, Vitest, Playwright, evals, and the release smoke check on the Mac | Core portfolio | Shell commands and lockfiles make checks reproducible. Large suites need scheduled laptop time. | Medium |
| Local filesystem | Versioned document sources, reports and redacted eval artifacts | Filesystem fixtures in MVP | Database blobs are convenient at small scale, with more DB retention and backup pressure. | Low |

## Compatibility and model decision

**Verified on 1 December 2026.** Vite documents Node 20.19+ or 22.12+ minimum lines and the Node release project lists Node 26 on its LTS schedule. Use the verified local Node 26 family and npm with a lockfile. Published metadata lists Python 3.11+ for FastAPI and 3.10+ for LangGraph and the MCP SDK, all compatible with the installed Python 3.13. FastAPI's documented native SSE API starts at 0.135.0. Current pandas and NumPy publish CPython 3.13 macOS ARM64 wheels. Confirm the complete uv resolution, selected Pydantic core/psycopg wheels, npm platform packages, and local database extension on the Mac before locking. Test the selected stable MCP stdio contract before phase 4. No packages were resolved or installed for this plan. [Vite](https://vite.dev/guide/) · [Node release schedule](https://github.com/nodejs/Release) · [FastAPI package](https://pypi.org/project/fastapi/) · [FastAPI SSE](https://fastapi.tiangolo.com/tutorial/server-sent-events/) · [LangGraph package](https://pypi.org/project/langgraph/) · [MCP package](https://pypi.org/project/mcp/) · [Pydantic](https://docs.pydantic.dev/latest/) · [psycopg](https://www.psycopg.org/psycopg3/docs/basic/install.html) · [pandas files](https://pypi.org/project/pandas/#files) · [NumPy files](https://pypi.org/project/numpy/#files) · [uv locking](https://docs.astral.sh/uv/concepts/projects/sync/)

Start with deterministic fixture responses. Once the vertical slice works, try **Qwen3 4B Q4_K_M** through native Ollama over loopback. Configure Ollama's documented local-only mode (`OLLAMA_NO_CLOUD=1`) and point FastAPI at the fixed local address. Use the chat API's JSON Schema format, a 4,096-token context, and disable thinking where supported. Validate strict schema and semantics in Python. Canonical SQL, scope, arithmetic, and output facts still come from code. Keep fixture mode and show a clear error if the model files are missing or Ollama is unavailable. Record the selected model digest, config, and measured outcomes. Consider an 8B four-bit model only if the 4B model misses a documented quality gate and the Mac shows ample memory headroom. [Ollama model tag](https://ollama.com/library/qwen3:4b-q4_K_M) · [Structured outputs](https://docs.ollama.com/capabilities/structured-outputs) · [Local-only configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) · [Thinking controls](https://docs.ollama.com/capabilities/thinking)

Phase 3 uses a cached **BGE-small-en-v1.5** model through Sentence Transformers on the CPU and stores 384-dimensional vectors in pgvector. The fixture versions and on-device model modes are explicitly labeled so their results can be evaluated separately. [BAAI model card](https://huggingface.co/BAAI/bge-small-en-v1.5)

Other stack references: [React](https://react.dev/learn) · [Tailwind](https://tailwindcss.com/docs/installation/using-vite) · [shadcn/ui for Vite](https://ui.shadcn.com/docs/installation/vite) · [SQLAlchemy](https://docs.sqlalchemy.org/) · [Alembic](https://alembic.sqlalchemy.org/) · [Docker Compose](https://docs.docker.com/compose/) · [Vitest](https://vitest.dev/guide/) · [Playwright](https://playwright.dev/docs/intro) · [Keycloak local Docker quick start](https://www.keycloak.org/getting-started/getting-started-docker)

Major decisions and their reconsideration criteria are recorded in [ADR 0001](adr/0001-initial-architecture.md).
