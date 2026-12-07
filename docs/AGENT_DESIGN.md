# Agent design

This design records the intended workflow contracts. The implemented graph uses fixed query shapes and resumes purchase processing from the decision in SQLite. [Running architecture](../README.md#how-the-workspace-works) · [Graph source](../apps/api/src/opspilot/delivery_graph.py)

Use a single LangGraph `StateGraph`. The model proposes intent and tool arguments. The graph and application choose valid transitions and enforce allowed capabilities. Tools are logical components in one codebase. The custom MCP process in phase 4 has one explicit, simulated boundary.

## Select the least complex method

| Use case | First design | Model contribution |
|---|---|---|
| On-time delivery decline | Fixed graph path, one scoped read-only SQL query and deterministic comparison | Map natural language into a typed objective and candidate query. Optionally verbalize verified facts. |
| Capacity, expenses, suppliers, complaints, inventory | One allowlisted query template per approved metric, deterministic aggregations | Pick supported intent and slots. Ask for clarification when period, scope, or metric is ambiguous. |
| Policy question | Structured retrieval workflow with citation checks and abstention | Explain supported policy spans. |
| Management report | Ordered SQL/retrieval/analytics/report path | Summarize typed facts and cite their references. Chart and CSV use deterministic data. |
| Purchase request | Deterministic policy check, durable approval state, simulated execution | Convert request into a proposed action with required fields. No action authority. |
| Open-ended recommendation | Defer autonomous execution. Offer a bounded report with assumptions and next questions. | Present possible interpretations, based on available evidence. |

Consider multiple agents only after a single graph has named quality or ownership problems. A separate worker might help when run types have sharply different permissions, independent evals show specialization lifts quality, or resource isolation is needed. Prefer graph subflows and isolated tools first. Define how to test cross-agent failures before expanding the topology.

## State contract

Use a versioned, JSON-serializable state and validated Pydantic contracts at I/O boundaries.

| Field | Type and owner | Purpose |
|---|---|---|
| `run_id`, `thread_id`, `state_version`, `trace_id` | UUID/string/int, server | Stable IDs, checkpoint compatibility and trace linkage |
| `principal_ref`, `org_id`, `scope_ref`, `policy_version` | Opaque typed IDs, server | Reload current authority before each privileged operation |
| `question_ref`, `as_of`, `timezone`, `dataset_version` | Opaque ID, datetime, enum/version | Reconstruct the bounded request and fixed demo clock |
| `intent`, `arguments`, `selected_tool` | Strict tagged union and tool ID | Use typed metric, dates, filters, and approved scope |
| `candidate_ref`, `tool_result_refs`, `evidence_refs`, `chart_ref` | IDs with status/schema version | Refer to persisted bounded artifacts and verified facts |
| `approval_ref`, `decision_ref`, `proposal_hash` | Optional typed references | Match an immutable simulated action and authoritative decision |
| `step_count`, `model_calls`, `tool_calls`, `retry_counts`, `token_budget`, `segment_deadline` | Integers, timestamp, counters owned by executor | Bound routing, recovery, concurrency, and local compute |
| `public_status`, `error_code`, `result_ref`, `missing_fields` | Enum plus safe references | Determine controlled terminal or clarification response |

Store large artifacts and access-scoped prompts outside checkpoints. Keep credentials, private reasoning, raw model output, and arbitrary tool objects out of state. Attach evidence using deterministic step and evidence identifiers. Preserve scope identifiers in state for reconciliation, and use the current permission decision for access.

## Nodes and conditional edges

| Node | Guarded transitions |
|---|---|
| `intake` | Valid request → classify. Invalid authorization or request shape → terminal denied/invalid. |
| `classify` | Typed intent → select. Missing metric/time/scope → clarification. Out-of-scope requests → controlled unsupported response. |
| `select` | Code filters registry against phase, principal, intent, and limits. Match → run path; missing/blocked capability → denied. |
| `plan_sql` | Build restricted candidate using the fixed metric schema. Normalize policy-conforming candidate → execute. Invalid candidate gets at most one repair within the budget; otherwise fail. |
| `execute_sql` | Perform restricted query. Validate columns and denominators. Verified rows → analytics; no rows → insufficient evidence. |
| `retrieve` | Authorized exact retrieval → evidence assembly. Low relevance or conflict → partial answer or abstain. |
| `analytics` | Run pure calculations and produce canonical evidence plus plot series → compose. |
| `prepare` | Persist immutable proposal revision and pending approval by stable key. Then checkpoint and wait. |
| `wait_for_decision` | `interrupt()` surfaces an approval reference. Resume re-reads authoritative decision. Approved → recheck and apply. Rejected/expired → terminal without effect. |
| `apply_simulated` | Validate current policies, permissions, fence, and matching hash. Invoke approved simulated tool with an effect key. Persist effect and audit. Changed payload/policy → stop and require a new proposal. |
| `compose` | Build output from facts, evidence and optional model wording. Validate numbers and citations. Use deterministic prose if schema or grounding breaks. |
| `finalize` | Commit result and public terminal event or safe error. Stop execution. |

An initial local limit is 12 application nodes per run, up to 3 model calls, 4 tool calls, one retry per transient dependency, and a 60-second execution segment. Start with a 4,096-token context and cap each call at roughly 3,000 input and 512 output tokens so there is room for template overhead. Cap ordinary run totals at 6,000 input and 1,024 output tokens. Use one generation slot and prefer one model call for the MVP. Estimate tokens before dispatch and retain actual counts for evaluation. A paused workflow releases its slot. Set approval expiry initially to 24 hours and enforce it independently of the LangGraph interrupt. Resumption begins a new segment under the same run budget and approval checks. Terminate on success, clarification, insufficient evidence, denied, invalid, failed, cancelled, rejected, expired, or exhausted limit. Explicit terminal states cannot be reopened by an SSE client.

## Tool registry

| Tool | Input → output | Authority |
|---|---|---|
| `delivery_sql` | Metric, fixed interval, permitted hub IDs and normalized SQL → typed rows and query evidence | Restricted SELECT on approved view. Scope parameters supplied by code. |
| `knowledge_search` | Question, effective date and allowed document labels → authorized chunks, ranks, citations | Scoped retrieval application identity. |
| `analytics` | Typed result rows → counts, rates, change, chart series | Pure function. Decimal/rounding policy shared with the reference oracle. |
| `report` | Verified facts and citations → report sections and export metadata | Validate claim references before publication. |
| `prepare_purchase` | Supplier, department, description, amount, currency, quote reference → immutable proposal ID | Can propose only. Validates items and simulated policy. |
| `mcp.submit_simulated_purchase` | Approved proposal/version and effect ID → simulated effect record | Executor-only. Checks app authorization and an approval-bound invocation. Can only write to the sandbox simulation. |

Model tool selection is limited to candidates exposed for the current node. Business calculations, access grants, selection of authority, SQL execution, and simulated writes remain deterministic. Schema-conforming output still receives semantic checks and scope validation. Test each tool with approved, invalid, empty, slow, and wrong-schema responses.

## Checkpoint, status, and recovery

Use a volatile checkpointer only in unit fixtures. Use a PostgreSQL saver with a dedicated role, stable run-based thread key, and synchronous durability where supported when approval becomes durable. Run the saver schema setup through an explicit bootstrap/migration operation. Preserve versioned node names while old runs can resume or migrate parked state explicitly. Set the job lease longer than the configured segment and recheck ownership before side effects. A takeover uses a new fence and reconciles the committed checkpoint and application effect/event ledger. Durably record each public event using a unique logical event key. Because checkpoint and journal writes can commit independently, replay reconciles them and never creates duplicate effects. Persist pending proposal before the separate interrupt node, and keep the interrupt node replay-safe. On resume `Command(resume=...)` carries a stored decision reference. The node executes again from its beginning and revalidates the database decision. [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) · [Durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution)

## Simple request

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant G as LangGraph executor
  participant P as PostgreSQL
  B->>A: Create scoped run
  A->>P: Commit run and job
  A-->>B: 202 and run ID
  B->>A: Open authorized SSE stream
  G->>P: Claim job and load state
  G->>G: Classify intent and validate SQL candidate
  G->>P: Execute scoped SELECT
  P-->>G: Bounded rows
  G->>G: Compute metrics and build evidence
  G->>P: Commit result and events
  A-->>B: Replay progress and show result
```

## Multi-tool request

```mermaid
sequenceDiagram
  participant G as LangGraph
  participant S as Scoped SQL
  participant K as Knowledge retrieval
  participant R as Report assembly
  G->>S: Fetch East Hub capacity facts
  S-->>G: Typed rows and query evidence
  G->>K: Fetch authorized escalation policy
  K-->>G: Effective version and cited spans
  G->>G: Compare measured load with cited policy threshold
  G->>R: Compose report from facts and references
  R-->>G: Validated report or labeled partial result
```

## Human approval request

The local fixture implementation persists the proposal, review, audit, and simulated effect in SQLite. A pending review is the durable pause. The worker re-enters the same graph with the saved proposal ID once the review is ready. The simulator receives the ID, revision and hash through the fixed MCP stdio tool, then re-reads the saved approval to authorize and commit the effect. The diagram below shows the planned PostgreSQL checkpoint variant.

```mermaid
sequenceDiagram
  participant G as LangGraph
  participant D as PostgreSQL
  participant M as Authorized manager
  participant A as Approval API
  participant S as Simulated MCP tool
  G->>D: Commit immutable proposal and pending decision
  G->>D: Checkpoint interrupt
  G-->>M: Approval card from authorized application view
  M->>A: Approve or reject exact revision
  A->>D: Commit decision and resume job atomically
  G->>D: Load checkpoint and authoritative decision
  alt Approved with current scope
    G->>S: Apply matching simulated effect key
    S->>D: Commit simulation and audit once
  else Rejected, expired or changed
    G->>D: Record terminal outcome with zero effects
  end
```
