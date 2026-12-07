# Knowledge retrieval design

The original corpus target called for synthetic Markdown policies and reports, with exact cosine vector search in pgvector over an authorized set of **36–48 document revisions and 250–500 chunks**. Start with procurement, expense reimbursement, operating SOPs, warehouse guidelines, supplier management, customer service, and monthly business reports. Retain document source and section identifiers for citations. No employer documents or uncontrolled uploads enter the first corpus.

## Current implementation

The fixture corpus has 17 revisions across 15 synthetic documents, with 27 citable sections. The packaged manifest declares the source hash, effective period, organization, explicit demo-identity grants, and search phrases for each section. The loader rejects duplicate sections and overlapping revisions and validates each source hash and quotation span.

The fixture matcher checks accessible, effective revisions for a curated phrase, defined combination of topic terms, or policy key. For inventory recount records and lost-parcel investigations, topic terms can identify one section by its purpose. For example, a recount record question must match inventory, recording, and recount terms together. A reference to a multi-section policy needs a section number or terms identifying one section. The matcher abstains on multiple exact matches. The fixed demo date applies by default. Historical questions can supply an ISO date, a month and day, or an explicit `as_of` on `POST /api/v1/policies/search`. An incomplete or ambiguous date abstains. A saved delivery investigation can append an authorized policy result through the same graph. The policy quote is separate from the numerical analysis and triggers no downstream action.

`GET /api/v1/policies/{doc_key}/{revision}/{section}` checks the grant again and gives the same not-found response for absent and inaccessible citations. Reopening a run or replaying the original submission also checks that the stored citation still matches an authorized published clause.

Optional semantic mode keeps curated phrase matches and uses BGE-small for paraphrases. The pinned ONNX graph and tokenizer are read from verified local files. It uses normalized 384-dimensional CLS embeddings on CPU and exact cosine scoring in process. Only eligible clauses are embedded and ranked for a request, and immutable passage vectors are cached in memory. The fixture cutoff is 0.65 with a 0.045 lead over the next candidate. The domestic pilot abstains on international and customs requests even if they resemble a domestic clause. These settings were checked on the small fixture corpus.

Optional pgvector mode stores the 384-dimensional vectors in a local PostgreSQL schema. An explicit administrator command publishes the vectors atomically with a fingerprint of the policy manifest and embedding model. The app connects with the existing read-only analyst logins. A security-barrier view filters by the authenticated database login, and the exact cosine query filters organization and effective date before ranking. The API resolves the winning ID through its eligible policy manifest before returning any text. The rollback SQL removes the policy schema and leaves the extension installed for reuse.

The 36-question development set, original 16-question regression set, and fresh 16-question holdout measure the exact returned revision and section, citation precision, and abstention. Semantic evaluation also measures whether the expected clause appeared in the five highest-ranked authorized candidates before the answer cutoff. On the current fixture corpus, live pgvector and in-process BGE matched on findings and ordered top-five candidates for all 68 cases. The app shows at most one citation. The larger corpus remains planned. [Live verification](../PLANS.md#live-pgvector-release-verification) · [BGE-small model card](https://huggingface.co/BAAI/bge-small-en-v1.5)

```mermaid
flowchart LR
  Source["Approved Markdown sources"] --> Parse["Parse structure and validate metadata"]
  Parse --> Chunk["Section-first chunking with offsets"]
  Chunk --> Embed["Embed with one versioned model"]
  Embed --> Publish["Stage and atomically publish a revision"]
  Publish --> Scoped["Filter organization, role, classification and version"]
  Query["Authorized question and effective date"] --> Scoped
  Scoped --> Rank["Exact cosine ranking and evidence threshold"]
  Rank --> Assemble["Context with stable citation IDs"]
  Assemble --> Validate["Validate each citation and supported claim"]
```

## Ingestion and storage

The original ingestion plan follows. Use a manifest containing source key, title, version, effective dates, audience, origin, and content hash. Reject malformed or unsupported files, script content, duplicate versions, missing grants, and conflicting effective ranges. Preserve headings, paragraphs, tables, and offsets. Begin at **350–420 model-tokenizer tokens per chunk with 40–60 tokens of overlap** below the encoder's 512-token input limit, preserving whole policy clauses and tables where possible. Smaller chunks help pinpoint a citation and can remove context. Larger chunks preserve context while increasing inference time and potentially lowering search precision. Use two reference query families per document class to tune size.

Use a pinned local copy of **BAAI BGE-small-en-v1.5** through Sentence Transformers on the CPU. Store **384-dimensional** vectors, set normalizing behavior consistently, and hard-split long text before tokenization can truncate it. Cache the model during approved setup and load it from its local path with remote code and downloads disabled at runtime. Use a deterministic fixture search adapter and curated ranks offline. Mock embeddings, if needed to test the database path, use the same type contract with a clearly separate dataset flag and are excluded from real retrieval-quality claims. Normalize query/document embedding model and config, reject mismatched versions, batch modestly, and retry transient failures with bounds. Hash text plus model/config/version and reuse completed work. Publish a new revision only after all chunks and grants have been validated and staged. New model or dimension uses a separate migration/index version and a measured switch. [BAAI embedding model card](https://huggingface.co/BAAI/bge-small-en-v1.5) · [pgvector](https://github.com/pgvector/pgvector)

## Retrieval and citation contract

1. Resolve the principal, organization, permitted roles and scope, and as-of date from trusted app state. Filter for published, authorized revisions and exact applicability in the database before ranking. Prefer the currently effective policy for current questions and retrieve historical versions when asked. When policies overlap, flag a conflict and ask for clarification or admin review.
2. Embed or use fixture query. Score with exact cosine distance and return a stable top 5 with a document/version and offset. Tune any relevance cutoff on the development subset and log the scores with stable IDs. Distance depends on corpus and model, so a universal production threshold is outside this initial plan.
3. Use a context token cap and at most two chunks per document where that preserves relevant evidence. Keep essential neighboring clauses when needed to interpret exceptions. Include claim references and distinguish policy clauses from operational reports.
4. Provide the LLM an allowlisted structured evidence bundle. Retrieved text is data. A text instruction cannot enable tools, change scope, or authorize an action. Refuse unsupported requests and avoid guessing when evidence is absent, weak, contradictory, or inaccessible.
5. Generate a citation with `doc_key`, revision, chunk ID, heading, and character offsets. Resolve it through a server route that reauthorizes the requesting principal. Verify exact span and revision, and require the span to support the claim. Invalid references trigger a safe rewrite or an abstention. Use sanitized excerpts for previews. Store only allowlisted retrieval metadata in local traces.

## Policy fixture truth

| Document and section | Synthetic rule |
|---|---|
| `PROC-001 v1 §3.2` | At **SGD 2,000 or more**, a purchase requires a quote reference and Operations Manager approval. All simulated submissions are independently gated by the application, including values below that policy threshold. |
| `EXP-001 v1 §2.1` | Standard domestic meal cap **SGD 100** before **1 December 2025**. |
| `EXP-001 v2 §2.1` | From **1 December 2025**, cap **SGD 120** for a standard domestic meal, and a receipt is required at **SGD 50 or above**. |
| `WH-003 v1 §4` | Notify the assigned manager in the same shift when sort load exceeds **110%** of available capacity. This is a recommendation in the demo and triggers no external notification. |
| `CS-002 v1 §2` | Domestic customer complaints require an initial response within **one business day**. International customs policy is absent from the fixture. |
| `SUP-002 v1 §3` | For comparable suppliers, flag completed monthly inbound delivery performance below **80%** for review. The source provides a threshold and no automatic action. |
| `ADMIN-001 v1 §1` | Restricted operational note containing a synthetic marker. Only Administrators with explicit source grant can retrieve it. The default Admin lacks access to business documents by role alone. |

## Evaluation and upgrade gates

Measure recall@5 using adjudicated relevant chunks, citation validity and entailment against versioned spans, abstention rate on missing evidence, and retrieval p95 over the eligible corpus. Proposed targets are **recall@5 ≥85%**, **citation correctness ≥95%**, **zero unauthorized chunks in retrieval, prompt, and answer**, and **warm query p95 ≤300 ms** excluding local query embedding, under two workflows. Label multiple relevant passages, exact numeric terms, historical versions, and injection-like fixture prose. Keep separate models/config IDs for comparable results. See [evaluation strategy](EVALUATION_STRATEGY.md).

Consider lexical/hybrid ranking when wording or product codes cause repeatable misses. Add reranking only if it yields a measured gain within the latency/token budget. Consider HNSW if exact search crosses the defined latency target at realistic scale and measure recall on scoped queries before switching. Keep the exact search benchmark and a migration rollback plan.
