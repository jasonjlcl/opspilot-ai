# OpsPilot AI

**Executive summary.** OpsPilot AI is a local decision-support workspace for **Harbor Finch Logistics**, a fictional parcel company. An analyst can investigate a drop in on-time deliveries, inspect the shipment counts behind it, and open the warehouse rule that applies. An operations manager can review a proposed purchase and see who approved it. All records, policies and identities are synthetic.

**Business problem.** A monthly delivery rate tells a manager that service slipped. Deciding where to investigate takes hub-level counts. Deciding whether to escalate takes the policy in force on the day. Authorizing a purchase requires a separate decision by someone responsible for that hub.

**Solution and intended users.** OpsPilot gives business analysts scoped queries, dated citations and exportable evidence in one workspace. The East Hub manager gets a review queue and a record of each decision. The default demo runs deterministically from bundled data. Local AI inference is optional.

[Run the local demo](docs/SETUP_GUIDE.md#start-the-demo) · [Two-minute walkthrough](#two-minute-walkthrough) · [Evaluation results](#what-the-evaluations-show)

## Four workflows in the running app

**Delivery performance investigation.** On-time deliveries fell from **930 of 1,000** in November 2025 to **860 of 1,000** in December, a decline of **7.0 percentage points**. East Hub contributed **60 of the 70 additional late deliveries**. That gives the analyst a hub to investigate. Establishing the cause would require further evidence. The chart, counts, executed SQL and report can all be inspected in the same run.

![Completed delivery investigation with both monthly counts, East Hub’s contribution and the SQL and export controls](docs/screenshots/delivery.jpg)

| Policy retrieval | Warehouse capacity analysis | Simulated purchase approvals |
| --- | --- | --- |
| Does a **SGD 130** domestic meal on 10 December exceed the cap? The app quotes the **SGD 120** limit in EXP-001 v2 §2.1. The November revision set the cap at SGD 100. | On **15 December 2025**, East Hub recorded a sort load of **120 against 100** available. WH-003 v1 §4 calls for same-shift notification above **110%**. The app shows the rule and leaves notification to the user. | An East analyst submits a **SGD 2,500** proposal with a quote. Only the separate East manager identity can approve or reject it. Approval creates a local simulation receipt and audit entry. |
| [![Dated policy excerpt and reimbursement verdict](docs/screenshots/policy.jpg)](docs/screenshots/policy.jpg) | [![East Hub capacity reading beside the escalation clause](docs/screenshots/capacity.jpg)](docs/screenshots/capacity.jpg) | [![Manager view showing the reviewed proposal, approval history and simulation receipt](docs/screenshots/purchase.jpg)](docs/screenshots/purchase.jpg) |

## Two-minute walkthrough

Start the [fixture workspace](docs/SETUP_GUIDE.md#start-the-demo) before the clock starts.

| Time | Show the decision and its evidence |
| --- | --- |
| 0:00–0:30 | As **Analyst · All hubs**, click **Run analysis** on the prefilled question. Point to the two denominators and East's 60 of 70. Open **View executed SQL**. |
| 0:30–0:55 | Replace the question with “Does a SGD 130 domestic meal comply on Dec 10, 2025?” and run it. In **Policy evidence**, show the verdict, revision and effective date. |
| 0:55–1:15 | Choose **Check East Hub sort capacity**, then **Run analysis**. Read the single dated observation alongside the 110% threshold. |
| 1:15–2:00 | Select **Analyst · East only**. In **Purchases → New simulated proposal**, use East Hub, Anchor Cartons, amount `2500`, quote `Q-DEMO-001` and description “Packing cartons for East Hub”. Submit for review. Select **Manager · East only**, expand **Policy and review history** and click **Approve simulation**. Show the receipt and the separate requester, reviewer and simulator entries. |

## What the evaluations show

The workflow graders exercise known cases against `harbor-finch-v1`, with a fixed analytical date of 8 January 2026. Policy retrieval uses 17 Markdown revisions across 15 synthetic documents, with 27 citable sections. A correct citation must identify the expected document, revision and section.

| Local benchmark | Verified result | What was checked |
| --- | --- | --- |
| Delivery comparison | **8/8** direct and **8/8** through LangGraph | The same eight cases on both paths, including counts, scope, clarification and how many SQL reads occurred. |
| End-to-end workflow grading | **6/6** policy and **5/5** purchase cases in each of two runs | In-process FastAPI, disposable SQLite journal, real local simulation tool. One run used phrase matching, the other cached BGE-small on CPU. Expected outcomes include abstention, denial, expiry and receipt replay. |
| Fresh policy holdout, 16 questions | **5/10** expected citations with rules alone, **9/10** with local semantic search. Both correctly withheld a citation on **6/6** negative cases. | Semantic search put the right clause in its top five on **10/10** answerable questions. The app returns at most one clause. All **9/9** citations it returned were correct. It withheld the mileage paperwork clause (S09). |
| Development and regression sets | Semantic search returned **19/20** expected citations and **16/16** expected abstentions on development, **10/10** and **6/6** on the original holdout. | The original holdout became a regression set after tuning. A purchase-approval paraphrase (R04) remains a development miss. |
| Live database release check | **68/68** Python tests passed, including **7/7** live database tests. | Recorded with PostgreSQL 18.7, pgvector 0.8.7 and cached BGE-small enabled. In a separate comparison, pgvector and in-process ranking agreed on the findings and ordered top five across **68/68** policy questions. |

These benchmarks cover two delivery months, one dated capacity reading and a small English-language policy collection. They establish reproducible behavior on these examples. Field accuracy, time saved and production throughput have yet to be measured. [Recorded results](PLANS.md#live-pgvector-release-verification) · [Grading protocol](docs/EVALUATION_STRATEGY.md) · [Reproduction commands](docs/SETUP_GUIDE.md#verify-locally)

## How the workspace works

```mermaid
flowchart TD
    UI["Analyst or manager · React workspace"] --> API["FastAPI · checks identity and scope"]
    API --> J[("Private SQLite journal<br/>runs, events, proposals and decisions")]
    J --> W["Local workers · one bounded LangGraph workflow"]
    W --> D["Delivery comparison or capacity reading<br/>fixed SQL over synthetic data"]
    W --> P["Policy lookup<br/>eligible revisions and exact citation"]
    W -->|"Saved manager approval"| T["One local MCP tool<br/>rechecks approval and records a receipt"]
    T --> J
    D --> R["Saved facts and evidence"]
    P --> R
    R --> J
    J -->|"API returns results and streams progress"| UI
```

The diagram follows the browser's saved workflows. A direct delivery endpoint also serves as a reference for checking the graph. [Workflow implementation](apps/api/src/opspilot/delivery_graph.py) · [API examples](docs/API_EXAMPLES.md)

| Technology | Job in the application |
| --- | --- |
| React, TypeScript and Vite | Present the question form, chart, citations and review queue. TypeScript checks the interface against the expected data shapes. Vite serves and builds the frontend. |
| Python, FastAPI, Pydantic and Uvicorn | Run the local API, validate incoming requests and stream saved progress to the browser using server-sent events. |
| LangGraph and SQLite | LangGraph limits which steps can run next. SQLite supplies the default analytical reads in memory. A separate SQLite file preserves investigations, reviews and receipts across restarts. |
| Markdown and optional BGE-small | Versioned source text supports exact quotations. The default uses phrase and topic rules. Optional BGE-small embeddings, computed locally with ONNX Runtime, help match paraphrases. |
| Optional PostgreSQL and pgvector | PostgreSQL can serve shipment reads through restricted database logins. pgvector can rank eligible policy sections by vector similarity. Capacity and the journal still use SQLite. |
| Optional Ollama and Qwen3 4B | A local model can confirm a delivery comparison or request clarification. Server code selects the query and calculates the figures. |
| Model Context Protocol (MCP) | Gives the worker one tool for recording an approved purchase simulation over local standard input/output. |
| pytest and Playwright | Check the API, data and workflow behavior in Python, then exercise a browser journey through results, downloads and access denial. |

## Engineering decisions and reliability

A conventional LLM chatbot can describe a likely explanation in prose. Here, an analyst can reopen the run, inspect the query that produced a number and check the revision behind a policy claim. A manager can trace a receipt back to a specific human decision.

- **Access restrictions.** The browser selects a synthetic identity on loopback. The server enforces hub scope and document grants, including on reopened runs, event streams, citations and exports. The identity selector demonstrates authorization. Production identity verification is outside the demo. [Access tests](tests/test_reports_access.py)
- **Fallbacks and missing evidence.** An ambiguous delivery request can ask for clarification before SQL. If optional Ollama times out or returns invalid output, the graph records the fallback and uses the validated deterministic plan. Policy search can abstain when evidence is weak. A configured PostgreSQL reader failure surfaces as an error. [Graph](apps/api/src/opspilot/delivery_graph.py) · [Database failure test](tests/test_postgres_config.py)
- **Recovery and review.** Saved event numbers let the browser reconnect. Retrying a submission with the same key and input recovers the existing record. Every purchase needs another eligible reviewer within 24 hours. The simulator rechecks the saved decision and commits the receipt and audit entry together. A retry can return the same receipt. [Run tests](tests/test_runs.py) · [Approval and replay tests](tests/test_purchases.py)
- **AI evaluation.** The direct calculation supplies a baseline for orchestration. Retrieval graders score candidate ranking, the final citation and the decision to abstain separately. This makes a missed clause visible even when all returned citations are correct. [Retrieval grader](apps/api/src/opspilot/evaluate_policies.py)

The optional Ubuntu lab adds metrics, recovery drills, and a read-only diagnostic API for local infrastructure administrators. Admins can ask about PostgreSQL, disk use or a failed run and reopen the saved evidence. [Ubuntu reliability runbook](docs/LINUX_RELIABILITY.md) · [AIOps guide](docs/LINUX_AIOPS.md)

**Release scope.** The four workflows, history, evidence and delivery exports are implemented locally. Model inference, semantic search, database-backed readers and timing logs are optional. Purchase execution is simulated. A larger operational dataset, broader evaluations and an OIDC sign-in exercise are future work. [Setup guide](docs/SETUP_GUIDE.md) · [Technical case study](docs/PORTFOLIO_CASE_STUDY.md) · [Design history and milestones](PLANS.md)
