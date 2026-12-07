# Database and synthetic dataset

The annual schema and generator below describe the planned dataset. The local release seeds two delivery months and one dated sort-capacity reading. The application journal uses SQLite. [Bundled data contract](../apps/api/src/opspilot/data/harbor-finch-v1.json) · [Database setup](SETUP_GUIDE.md#postgresql-delivery-reader)

Use PostgreSQL 18. Model Harbor Finch Logistics as one fictional organization with three hubs and a small second synthetic organization reserved for isolation tests. The generator covers **1 January–31 December 2025**. The demonstration uses the fixed time **8 January 2026 00:00 Asia/Singapore**.

## Types and schema conventions

Unless specified, `id` is a UUID PK, `org_id` is a required UUID FK to `organizations`, and timestamps use `timestamptz` stored in UTC. Natural keys are unique within an organization. For scoped parent/child links use FK `(org_id, parent_id)` to the parent's unique `(org_id, id)`. Mark fields nullable only for explicit states such as an unfinished delivery. Use `numeric(12,2)` for amounts, a checked three-letter currency restricted initially to SGD, `date` for business-date facts, and bounded JSONB for schema-versioned metadata. Use restrictive delete rules for business entities and durable audit records. Permission roles have separate login identities from domain employees. Begin with declarative constraints; apply cross-row invariants in transactions where declarative checks cannot express them.

## Business tables

| Table | Key fields and types | Integrity and indexes |
|---|---|---|
| `organizations` | UUID PK, `slug text`, `name text`, `timezone text` | Unique slug. |
| `departments` | UUID PK, org FK, `code text`, `name text` | Unique org/code. |
| `employees` | UUID PK, org FK, department FK, `employee_no text`, `display_name text`, `active boolean` | Unique org/employee number. Generated identities only. |
| `suppliers` | UUID PK, org FK, `code text`, `name text`, `category text`, `active boolean` | Unique org/code. |
| `customers` | UUID PK, org FK, `customer_no text`, `segment text`, `region text` | Unique org/customer number. No real contacts or addresses. |
| `products` | UUID PK, org FK, `sku text`, `category text`, default supplier FK, `reorder_point int` | Unique org/SKU and nonnegative reorder point. |
| `warehouses` | UUID PK, org FK, department FK, `code text`, `region text`, `base_daily_capacity int` | Unique org/code, positive capacity. |
| `warehouse_daily_metrics` | Composite PK org, warehouse FK, `business_date date`; `sort_load int`, `available_capacity int`, `incident_code text?` | Nonnegative load and positive capacity. Date-first index for regional comparisons. Includes cross-dock load. |
| `orders` | UUID PK, org FK, customer FK, `external_no text`, `ordered_at timestamptz`, `status text`, `total numeric(12,2)`, `currency char(3)` | Unique external number in org. Date index and nonnegative total. |
| `order_items` | Composite PK org, order FK, `line_no int`; product FK, `quantity int`, `unit_price numeric(12,2)` | Positive quantity and valid price. |
| `shipments` | UUID PK, org FK, order FK, warehouse FK, `promised_at timestamptz`, `delivered_at timestamptz?`, `status text`, `delay_reason text?` | MVP uses at most one shipment per order. Delivered state requires a delivery timestamp. Compare promised/delivered instants, and cohort by local promised month. Index org, promised time, hub with delivered partial index if supported by the plan. |
| `supplier_deliveries` | UUID PK, org FK, supplier FK, warehouse FK, `due_at timestamptz`, `received_at timestamptz?`, `status text` | Unique delivery number per org. Index org, supplier, due time. |
| `inventory` | Composite PK org, warehouse FK, product FK, `snapshot_date date`; `on_hand int`, `reserved int`, `reorder_point int` | Nonnegative counts and reserved ≤ on hand. Index org, SKU and date via product ID. |
| `operating_expenses` | UUID PK, org FK, department FK, `business_date date`, `category text`, `amount numeric(12,2)`, `currency char(3)` | Amount nonnegative. Index org/date/department. |
| `purchase_requests` | UUID PK, org FK, supplier FK, department FK, requester principal FK, `proposal_version int`, `payload_hash text`, `amount numeric(12,2)`, `currency char(3)`, `quote_ref text?`, `status text` | Positive amount. Proposal revisions immutable. Unique run/logical proposal attempt. Index org/status/department. |
| `customer_complaints` | UUID PK, org FK, customer FK, order FK, `received_at timestamptz`, `category text`, `severity smallint`, `status text` | Severity 1–5. Index org/received time/category. No copied communications. |

## Knowledge and application tables

| Table | Key fields and types | Integrity and indexes |
|---|---|---|
| `principals` | UUID PK, org FK, employee FK nullable, `issuer text`, `subject text`, `active boolean` | Unique issuer/subject within org. Role enum and scope assignments stored in grants. |
| `principal_role_grants` | UUID PK, org FK, principal FK, `role text`, scope hub/department FKs nullable, validity interval | Explicit scope kind for organization, hub, department, or admin. Scoped unique active grants; composite FKs prevent cross-org associations. |
| `company_documents` | UUID PK, org FK, `doc_key text`, `version int`, `title text`, `classification text`, `body_ref text`, `source_hash text`, `effective_from date`, `effective_to date?`, `status text` | Unique org/key/version. One published applicable revision per date for a logical policy. Track staging/retirement. Index org/key/effective dates. |
| `document_access_grants` | UUID PK, org FK, document-version FK, `role text`, optional department or hub FK | Explicit scope for each published revision. Version/retrieval metadata uses the same access rules. |
| `document_chunks` | UUID PK, org FK, document-version FK, `ordinal int`, `section text`, `char_start int`, `char_end int`, `body text`, `embedding vector(384)`, `embedding_model text`, `chunk_hash text` | Unique document version/ordinal for active configuration. Nonnegative offsets and start < end. Index org/document ID. Exact cosine search at first. Fixture vectors are isolated from vectors produced by the on-device model. |
| `agent_runs` | UUID PK, org FK, principal FK, `thread_id text`, `request_hash text`, `idem_key text`, `status text`, `graph_version int`, `dataset_version text`, `trace_id text?`, `result jsonb?`, timestamps | Unique org/principal/idem key and unique thread ID. Index org/principal/created time and scheduled status. |
| `run_jobs` | UUID PK, org FK, run FK, `logical_key text`, `segment int`, `status text`, `fence bigint`, `lease_until timestamptz?`, `next_attempt_at timestamptz`, `sent_at timestamptz?` | Unique run/logical key. Index ready status/next attempt and expired leases. Acts as the durable queue for the local executor. |
| `run_events` | Composite PK org, run FK, `seq bigint`; `logical_key text`, `type text`, `safe_payload jsonb`, timestamp | Unique logical event key per run. Allocate seq transactionally under run lock. Replaying does not duplicate an event. |
| `run_evidence` | UUID PK, org FK, run FK, `logical_key text`, `kind text`, `artifact_ref text`, optional content/version reference and validated hash | Unique run/logical key. Support result and revision references without copying large payloads into checkpoints. |
| `tool_executions` | UUID PK, org FK, run FK, `step_key text`, `attempt int`, `tool_name text`, `status text`, `duration_ms int`, `evidence_id uuid?` | Unique run/step/attempt. Nonnegative duration and index by run. |
| `approvals` | UUID PK, org FK, run FK, proposal FK, `payload_hash text`, `status text`, `expires_at timestamptz`, approver principal FK nullable, `decided_at timestamptz?`, `reason text?` | Unique proposal revision. Atomic compare-and-set from pending. Decision timestamp and actor required for approval/rejection. Index assigned scope/status via proposal and expiry. |
| `simulated_effects` | UUID PK, org FK, proposal FK, approval FK, `effect_key text`, `result jsonb`, `created_at timestamptz` | Unique org/effect key and one applied effect per proposal revision. Effect and audit record commit together. |
| `audit_logs` | UUID PK, org FK, actor reference, `action text`, `target_type text`, `target_id uuid`, `outcome text`, `correlation_id text`, `safe_detail jsonb`, timestamp | Runtime append permission only. Index org/time and org/correlation ID. |
| LangGraph checkpoint tables | Package-managed schema with indexed thread/checkpoint IDs | Dedicated role. Create during explicit bootstrap using selected package tooling and test durable restore against the application ledger. |

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ DEPARTMENTS : owns
    DEPARTMENTS ||--o{ EMPLOYEES : staffs
    DEPARTMENTS ||--o{ WAREHOUSES : operates
    DEPARTMENTS ||--o{ OPERATING_EXPENSES : incurs
    ORGANIZATIONS ||--o{ PRINCIPALS : authorizes
    PRINCIPALS ||--o{ PRINCIPAL_ROLE_GRANTS : receives
    PRINCIPALS ||--o{ AGENT_RUNS : starts
    CUSTOMERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : ordered
    ORDERS ||--o| SHIPMENTS : fulfills
    WAREHOUSES ||--o{ SHIPMENTS : dispatches
    WAREHOUSES ||--o{ WAREHOUSE_DAILY_METRICS : tracks
    WAREHOUSES ||--o{ INVENTORY : stocks
    PRODUCTS ||--o{ INVENTORY : counts
    SUPPLIERS ||--o{ PRODUCTS : supplies
    SUPPLIERS ||--o{ SUPPLIER_DELIVERIES : delivers
    WAREHOUSES ||--o{ SUPPLIER_DELIVERIES : receives
    CUSTOMERS ||--o{ CUSTOMER_COMPLAINTS : files
    ORDERS ||--o{ CUSTOMER_COMPLAINTS : references
    PRINCIPALS ||--o{ PURCHASE_REQUESTS : proposes
    SUPPLIERS ||--o{ PURCHASE_REQUESTS : specified
    COMPANY_DOCUMENTS ||--o{ DOCUMENT_ACCESS_GRANTS : scopes
    COMPANY_DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    AGENT_RUNS ||--o{ RUN_JOBS : schedules
    AGENT_RUNS ||--o{ RUN_EVENTS : emits
    AGENT_RUNS ||--o{ RUN_EVIDENCE : anchors
    AGENT_RUNS ||--o{ TOOL_EXECUTIONS : records
    AGENT_RUNS ||--o{ APPROVALS : awaits
    PURCHASE_REQUESTS ||--o| APPROVALS : binds
    APPROVALS ||--o| SIMULATED_EFFECTS : permits
    ORGANIZATIONS ||--o{ AUDIT_LOGS : retains
```

Start with `reporting.delivery_fact`, a scoped view showing approved domain fields without customer identifiers. Ground-truth queries and additional approved views enter with their cases. Use grant tests and an exactly scoped transaction context. Run DB tests against PostgreSQL, including absent/wrong context, unauthorized views, date boundaries, mixed currencies, and reload after restart. [PostgreSQL 18 documentation](https://www.postgresql.org/docs/18/) · [pgvector exact search](https://github.com/pgvector/pgvector)

## Reproducible generation

- **Tiny fixture:** start with roughly 30–100 rows to exercise date boundaries, rounding, cancellation, open shipments, empty results, and role scope. Separately seed the exact public comparison fixture for manual acceptance.
- **Default annual fixture:** approximately 12–14k orders, 12k eligible completed shipments, three hubs, six departments, 35–50 employees, 12–20 suppliers, around 2k customers, 100–150 products, about 450 warehouse/product stock series sampled weekly, 36–48 documents or revisions, and 250–500 chunks. These are generation targets. Create 2025 records in chronological order with stable sorting.
- Set master seed **20251201**, per-table RNG seeds derived from a stable hash of seed and table name, deterministic UUIDv5 keys, a fixture and generator version, and sorted canonical outputs. Persist a manifest of seed, input version, row counts, checksum, timezone, and demo date. Constrain generated rows to declared scenarios using a reserved fixture cohort and deterministic allocation. The generator asserts exact cohort totals and integrity after adding seeded noise.
- Scale holiday demand in November–December, put East Hub under a December load spike, and vary supplier delay probabilities. Generate extra expedited costs and late/damage complaints correlated with the congestion scenario. Introduce SKU stockouts after delayed supply, then restore balances on receipts. Keep costs and inventory as independent tables with documented join grains. Scenario patterns are synthetic design choices.
- A `wide` fixture may scale historical traffic 10× with a separate dataset ID. Preserve and test the golden cohort separately. Keep raw data and manifests under `data/`, and use an independent Python reference aggregation to validate seeded truths. Any public fixture addition needs prior approval and a source/license record.

## Ground-truth contracts

Relative dates use the fixed demo clock and complete Asia/Singapore calendar periods. A delivery's reporting month is its promised local date. Count only delivered shipments with both promised and delivered timestamps, exclude cancelled and still-open shipments, and treat delivery at exactly the promised instant as on time. Percentages are aggregate numerator/denominator. A zero denominator yields insufficient evidence.

| Oracle | Intended result and evidence |
|---|---|
| GT-01 delivery comparison | November 2025 North 282/300, East 372/400, West 276/300. December North 279/300, East 312/400, West 269/300. Network 930/1,000 → 860/1,000, **−7.0 pp**. East 60 of 70 additional late shipments, or 85.7%. East alone is 93.0% → 78.0%. |
| GT-02 East operational detail | Dec 15 East sort load 120 vs capacity 100, **120% utilization**. East late deliveries coded sorting backlog increase from **8** in November to **60** in December, an increase of 52. This code trend supports a possible explanation. GT-01 measures the hub contribution to a change, and reasons measure a subset. |
| GT-03 expenses | December department totals are Transport SGD 46,000, Warehousing SGD 42,000, Customer Support SGD 32,000. Comparable sum SGD 120,000. November Transport SGD 40,000, so Transport increases **15.0%**. Other departments carry no in-scope expenses in this December comparison fixture. |
| GT-04 inbound supplier delivery | December on-time receipt ratio from completed inbound shipments: Anchor Cartons `SUP-A` **36/40 = 90%**, Boreal Packing `SUP-B` **25/40 = 62.5%**. Supplier comparison uses inbound due month. |
| GT-05 inventory | East `SKU-042` 31 December snapshot: **0 on hand**, **0 reserved**, reorder point **20**. Count one shortage for this SKU lookup. |
| GT-06 complaints | Damage category rises **18 → 27** from November to December, **+50%**. December total **80**: 34 late, 27 damage, 19 other. |
| GT-07 policy evidence | Compare the active expense policy, procurement rules, and warehouse escalation in [RAG fixture truth](RAG_DESIGN.md#policy-fixture-truth). |
| GT-08 edge cases | Cancelled/open shipments and cohort boundary rows have explicit excluded/included IDs. Jan 2026 after dataset cutoff has no eligible shipments. Out-of-scope second-organization decoys must never enter counts or citations. |

These expected values are specified fixture properties. They are not runtime evaluation or performance results.
