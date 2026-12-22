# Mem0 observability rollout

Branch `feature/grafana-cloud-memory-tracing` from `personal/main`. Keep Langfuse local. Use the existing Homebrew Alloy service on a dedicated loopback receiver so PLM can start and stop independently.

## Phase 1 • Cloud delivery

- [x] Supervisor — check Docker, PLM startup, Homebrew config and Keychain availability.
- [x] Export agent and supervisor — isolate OTLP and Langfuse exporters and test both paths.
- [x] HTTP agent and supervisor — record resolved route templates on successful and failed requests.
- [x] Supervisor — install and verify Alloy, test a synthetic span and check Cloud delivery.
- [x] Verify an authenticated add/search through the running Docker deployment and find the same trace in Tempo and Langfuse.

## Phase 2 • Memory operations

- [x] Stages agent and supervisor — sync and async add/search spans, stage timings, result counts and privacy tests.
- [x] Validate real inference, embeddings, vector storage and history writes.
- [ ] Exercise an enabled graph provider and reranker.

## Phase 3 and 4 worklist

- [x] Dashboard agent — draft classic Grafana dashboard.
- [x] Attribution agent — allowlist client headers on server root spans.
- [x] Supervisor — derive metrics and HTTP summary events from completed spans.
- [x] Supervisor — verify Cloud labels, dashboard queries and distribution, logs and trace IDs.
- [x] Supervisor — validate rollout settings and document residual gaps.

## Follow-up

- [ ] TypeScript exporter parity and client correlation.
- [x] Phase 3 — bounded operation, token and latency metrics and Grafana Cloud dashboards.
- [x] Phase 4 — bounded agent attribution and HTTP summary logs linked to traces.
- [ ] Phase 4 — client-side MCP instrumentation and trusted cross-process trace propagation.
- [ ] Phase 5 — retrieval usefulness, deduplication and model cost evaluation.

## Verification record

Homebrew Alloy listens on 127.0.0.1:14319. The development env enables Cloud
traces and the pilot env enables dual export on the next container creation.
Both files stay outside Git. The local Grafana stack is unused.

The synthetic host span and Docker add/search exercise increased the Cloud
exporter sent count from zero to 13. Docker trace `d5efa4da3131b6aa6b25e79b21ec1f4e`
used mocked storage and inference. This verifies transport, not live retrieval
or Cloud query visibility. The image lacked optional spaCy models.
105 focused tests passed and Ruff passed. Both Compose configurations validated.

## Live validation • 2026-12-22

Ran two rounds against an isolated pilot Compose project with real oMLX
Ministral and Qwen embeddings, Qdrant, PostgreSQL and local Langfuse. Used the
installed Mem0 development and Qdrant images with the current source because
the pilot pins were unavailable. Removed the test project and its volumes.

Tempo and Langfuse returned identical span IDs and parents for all 56 spans
across eight requests. No test content markers or configured credentials
appeared in the checked payloads. Tempo indexing took longer than nine seconds
on the repeat run. Retry by request ID before diagnosing missing exports.

The first run exposed a three-field graph tuple counted as three search results.
A failing regression test reproduced it. Restricting counts to result lists
removed the misleading attribute. All 106 focused tests passed.

| Repeat run | HTTP | Spans | Trace ID |
| --- | --- | --- | --- |
| Add one fact | 200 | 11 | `9dec88ba52665f3490f5759b4f19504d` |
| Retrieve same memory ID | 200 | 8 | `6605afe5bb94b152ae09c2468e38898a` |
| Different user, zero results | 200 | 8 | `bc2784d36e13d75387aa2f0bbd5288ed` |
| Missing query | 422 | 1 | `1f03592dc84e2d58ef89d38260499d5b` |

Graph and reranking providers were disabled. The graph helper spans measure
local calls only. The live REST path used synchronous Memory operations.

## Metrics and HTTP logs • live verification

The development API is live with both signals. Pilot settings take effect on
container creation. Alloy was reloaded on the existing port. The published
dashboard UID is `mem0-operations-v1`. All 12 PromQL and LogQL queries across
9 panels returned data when evaluated against the validation instance.

The disposable pilot used local inference and Qdrant. A matching search and
an isolated-user search produced one hit and one empty result. Cloud reported
1,399 LLM input tokens, 32 output tokens and 36 embedding input tokens.
The repeated test used the plugin header pair MEM0_PLUGIN and codex.
Cloud metrics counted three 2xx requests and one 4xx request for codex.
Loki and Tempo agreed on trace `2718af2bd6909315a2d8ea2e936e6dc3`.
These requests simulated plugin headers. The MCP client itself was not run.

Removed validation volumes. The development OpenAPI document returned 200
with 34 routes. The absent /api/health endpoint returned 404. Both appeared
in Loki with matching trace metadata. Successful pilot probes are filtered
from HTTP summaries and counters. 109 focused tests passed.
