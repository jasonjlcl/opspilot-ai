# OpsPilot AI case study

Harbor Finch Logistics is a fictional operations team. Its analysts need to explain missed deliveries, cite the policy that applies, and send simulated purchases to an eligible manager. OpsPilot keeps the data, models, approval ledger, and verification on one Mac.

## Design

- An investigation stores a question and event cursor in a private SQLite journal. A single LangGraph worker validates the requested scope, runs a fixed parameterized query, and saves typed facts. The React chart, table, and report use the same counts. A direct API provides a reference for the graph.
- Policy lookup filters revisions by actor, organization, and effective date before scoring. The fixture mode matches phrases. Cached BGE-small uses local CPU embeddings. A policy claim can be reopened at its exact version and section.
- A purchase proposal pauses in the SQLite journal until an eligible manager decides. The MCP tool over stdio independently checks the matching proposal, scope, expiry, and saved decision. The receipt and audit event commit together.
- The demo uses browser-selectable synthetic identities with loopback peer and origin checks. Saved runs, streams, exports, citations, and purchases each check server-side access. A local OIDC exercise is an optional follow-up.

## Reproduce the demo

1. Start the [fixture workspace](SETUP_GUIDE.md#start-the-demo). Run the prefilled delivery investigation. Compare **930/1,000** in November with **860/1,000** in December and verify the **−7.0 pp** change.
2. Open the executed SQL and use **Download CSV** and **Download printable report**. Reload and reopen the saved run. Switch to the East-only analyst and ask for North Hub to see the scope check.
3. Choose **Check East Hub sort capacity**. Verify **120 measured against 100 available** on 15 December and the **110%** escalation threshold in WH-003 v1 §4. Ask about a SGD 130 domestic meal on 10 December and confirm it exceeds the cited SGD 120 cap.
4. Submit a simulated East purchase of SGD 2,500 for Anchor Cartons. See the cited quote requirement, then provide Q-DEMO-001. Switch to the East manager and approve. Switch back and verify one saved simulation receipt.
5. With cached dependencies and the model available, reproduce the delivery comparison, workflow grades and holdout results. [Verification commands](SETUP_GUIDE.md#verify-locally) · [API examples](API_EXAMPLES.md)

## Measured results and limits

| Measure | Local evidence |
|---|---|
| Delivery grading | The direct function and LangGraph each passed 8/8 fixture cases. East contributed 60 of the 70 additional late deliveries in the canonical comparison. |
| Workflow grading | The fixture and BGE-small runs each passed 6/6 policy workflows and 5/5 simulated purchase workflows. |
| Cached retrieval | The fresh holdout returned 9/10 expected citations and correctly abstained on 6/6 unsupported questions. The expected clause appeared in the top five for 10/10 answerable questions. |
| Live pgvector retrieval | All seven live database tests passed. Findings and ordered top-five candidates matched in-process BGE across 68 policy evaluation cases. |
| On-device delivery classification | Earlier cached Qwen3 4B CPU runs matched the fixture result. The full workflow measured about 4.6 seconds cold and 0.76–0.84 seconds over three warm requests. |

The corpus contains 17 synthetic policy revisions. The capacity example contains one dated reading, so the app reports a specific observation and its rule. One purchase-approval paraphrase and one mileage paraphrase still miss in the retrieval benchmarks. The recorded on-device times describe a small local sample. [Verification details](../PLANS.md)
