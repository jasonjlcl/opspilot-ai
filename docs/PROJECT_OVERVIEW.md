# OpsPilot AI — Project overview

This is the original project brief from 1 December 2026. The local release now includes all four workflows. [Current portfolio overview](../README.md)

OpsPilot AI is an agentic business operations platform for **Harbor Finch Logistics**, a fictional parcel delivery and e-commerce fulfillment company. The portfolio project shows how a business user can ask a natural-language question, see how it was answered, and review proposed actions in an approval workflow. The engineering focus is on dependable execution and explainable trade-offs.

## The first demonstration

A Business Analyst asks, “Why did our on-time delivery rate decrease last month?” The demo clock is fixed to 8 January 2026 in Asia/Singapore. OpsPilot resolves the comparison to November and December 2025, selects the permitted analytical tool, generates one scoped read-only query, validates and executes it, and calculates the difference from the returned counts. The interface shows a chart, evidence, and normalized SQL. The reference fixture contains a decline from 93.0% to 86.0%, with East Hub responsible for 60 of the 70 additional late deliveries. That establishes a contribution to the change. Causal attribution would require further evidence. See the [product acceptance procedure](PRODUCT_REQUIREMENTS.md#verify-the-first-workflow) and [fixture contracts](DATABASE_DESIGN.md#ground-truth-contracts).

The next demonstration adds evidence from a versioned policy document. A later one shows a simulated purchase request waiting for a manager, then resuming after a verified decision. All identities, records, policies, and integration targets in the initial project are synthetic. Any future public dataset needs explicit approval and a provenance and licensing record.

## Scope and checkpoints

| Milestone | Demonstrates | Target |
|---|---|---|
| MVP | One natural-language KPI workflow from intent through a guarded query and evidence-backed response, with a recording of run progress | End of phase 2 |
| Local portfolio release | On-device model and RAG, one MCP approval flow, role-aware screens, an evaluated regression suite, and a reproducible offline demo | End of phase 7 |

Use the MVP as the acceptance gate for broader capabilities. Explain the manual oracle, baseline comparison, and failure cases before adding dashboards, model routing, or integration breadth. The [roadmap](DEVELOPMENT_ROADMAP.md) estimates **76–98 hours** for the local portfolio release.

## Technology and operating assumptions

React/Vite on macOS, a native Python 3.13 FastAPI app, one LangGraph workflow, and PostgreSQL 18 through Colima form the local baseline. Start the VM allocation at 4 vCPU and 4 GiB when service startup is authorized. Build the MVP with a deterministic fixture model first, then verify native Ollama with Qwen3 4B Q4 on the Mac. Later phases add CPU embeddings, pgvector, one simulated MCP connector, and local traces. The demo and automated tests run locally. The recurring service-fee target is **$0/month**. [Architecture and stack assessment](SYSTEM_ARCHITECTURE.md) · [Hardware and cost assumptions](HARDWARE_AND_COST_BUDGET.md)

## Where to work

- [PLANS.md](../PLANS.md) holds milestone status, decisions, and approval gates.
- [AGENTS.md](../AGENTS.md) describes repository conventions and testing expectations.
- [Product requirements and frontend design](PRODUCT_REQUIREMENTS.md) define the MVP and the eight planned screens.
- [Agent workflow](AGENT_DESIGN.md), [database](DATABASE_DESIGN.md), [RAG](RAG_DESIGN.md), and [security](SECURITY_DESIGN.md) define the design contracts.
- [Evaluation strategy](EVALUATION_STRATEGY.md) includes the initial 36-case suite. [Learning guide](LEARNING_GUIDE.md) connects implementation milestones to interview preparation.
