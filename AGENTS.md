# OpsPilot AI repository guidance

Start with [PLANS.md](PLANS.md), the [product requirements](docs/PRODUCT_REQUIREMENTS.md), and [ADR 0001](docs/adr/0001-initial-architecture.md). The local release includes delivery, policy, capacity and simulated purchase workflows. See the [portfolio overview](README.md) for implemented and optional capabilities. Follow the recorded scope and approvals in PLANS.md.

- Keep a modular FastAPI monolith, one LangGraph graph, native development, and small changes. Explain what the change does, why it is needed, its failure boundary, and how to verify it.
- Use synthetic fixtures or explicitly approved public data. Keep the project runnable on the Mac with loopback-only services, fixture identities, cached local models, and local logs. Use on-device inference and embeddings only.
- Enforce permission checks in server code. Keep SQL reader and application writer credentials separate, use bounded validated queries, and require a durable approval for simulated writes. Never enable arbitrary shell or real employer integrations.
- Keep secrets out of Git, shell output, traces, prompts, and browser bundle. Use placeholder-only configuration examples. Ask before starting services or altering machine settings, installing packages, downloading models, or publishing.
- Use uv and npm lockfiles, reversible migrations, and stable fixtures. Test the normal entry point, a denied path when relevant, and replay/retry behavior on effects. Run automated checks locally with secret-free fixtures.
- Record changed scope, assumptions, test evidence, and the current milestone in PLANS.md. Distinguish offline estimates, mock test results, and on-device measurements.
