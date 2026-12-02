# Hardware and operating cost budget

**Plan updated 1 December 2026** · **Operating target: $0/month in recurring service fees.**

OpsPilot runs on the existing Mac. Local generation, embeddings, database, storage, traces, and test execution have no per-call or hosted service charges. Internet access is needed once to obtain approved dependencies and model files. After setup, the demo should run with those assets cached and with application traffic limited to local addresses. Normal electricity, internet service, and existing hardware costs still apply.

## Hardware baseline

The prior [hardware assessment](../../hardware_assessment.md) measured the 15-inch MacBook Air M5 (2026), 10 CPU and 10 GPU cores, 24 GiB unified memory, 1 TB SSD, and 816.3 GiB available at assessment. It verified native developer CLI availability and did not establish a running Docker daemon, PostgreSQL readiness, or local model throughput. The earlier report considered multiple infrastructure options. The current project plan selects the local-only path.

| Phase and workload | Estimated whole-Mac RAM | Colima VM | Estimated DB storage | Estimated host CPU and key constraint |
|---|---:|---|---:|---|
| Phase 0 · setup checks | 6–9 GiB | Off until approved, then 4 GiB / 4 vCPU | 0.3–1 GiB after initialization | 5–20%, with transient setup work |
| Phase 1 · fixture MVP | 8–13 GiB | 4 GiB / 4 vCPU | 0.5–2 GiB | 10–35% during ordinary app development |
| Phase 2 · 4B Q4 local model | 11–18 GiB | 4 GiB / 4 vCPU | 0.5–2 GiB | 10–40% CPU plus Metal load. Prefill length and model residency matter. |
| Phases 3–4 · RAG and approvals | 12–19 GiB with model loaded | 4 GiB / 4 vCPU | 1–4 GiB | 15–55% CPU plus possible Metal load. Heavy indexing runs separately. |
| Phases 5–7 · evaluations and local demo | 10–17 GiB for fixture checks or a warm 4B demo | 4 GiB / 4 vCPU | 2–6 GiB including test working data | Up to ~65% CPU during test or indexing bursts. Schedule heavy phases separately. |

Ranges are planning estimates, not benchmark results. Keep one native generation slot and start at 4,096 context tokens. Use up to two app workflow slots for fixture and lightweight work and one local Playwright worker. Limit initial embedding/index batches to 16–32 chunks with one CPU worker. Pause bulk indexing or full browser suites before measuring generation throughput. Increase Colima RAM to 6 GiB only if the database or optional local identity experiment needs it and host memory pressure stays low. Try an 8B four-bit model in a separate session only if quality measurements justify it. [Colima resources](https://www.colima.run/docs/configuration/) · [Ollama context settings](https://docs.ollama.com/context-length)

Plan **15–35 GiB** for image layers, tooling, reports, and fixtures, with additional space for the selected chat and embedding models. The Ollama 4B four-bit tag is about **2.6 GB** on disk. For 500 chunks, 384-dimensional float32 vector values alone consume about **0.73 MiB** before rows, text, and indexing overhead. Keep trace retention bounded and back up any database data worth retaining before resets. [Qwen3 4B model file](https://ollama.com/library/qwen3:4b-q4_K_M) · [BAAI embedding model card](https://huggingface.co/BAAI/bge-small-en-v1.5)

## Workload scenarios

| Scenario | Included components | Recurring service fees | What to measure |
|---|---|---:|---|
| Fixture development | Native app, PostgreSQL, deterministic adapters, local logs | **$0/month** | Correctness, fixture p95, DB footprint |
| On-device portfolio demo | Fixture stack plus native Ollama and local CPU embeddings | **$0/month** | Warm/cold response time, token/s, peak pressure, retrieval quality |
| Heavier evaluation run | Local batch, DB, one model, one browser worker scheduled separately | **$0/month** | Runtime, model throughput, memory pressure, SSD growth |

The package and model downloads, setup, and runtime checks belong to a later approved implementation session. Local inference can be slower and less reliable at structured intent than a larger model. Keep the deterministic path reproducible, label which mode produced each result, and use measured quality and memory pressure to decide whether to change models.
