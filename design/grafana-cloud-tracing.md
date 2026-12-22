# Mem0 observability rollout

Branch `feature/grafana-cloud-memory-tracing` from `personal/main`. Keep Langfuse local. Use the existing Homebrew Alloy service on a dedicated loopback receiver so PLM can start and stop independently.

## Phase 1 • Cloud delivery

- [x] Supervisor — check Docker, PLM startup, Homebrew config and Keychain availability.
- [x] Export agent and supervisor — isolate OTLP and Langfuse exporters and test both paths.
- [x] HTTP agent and supervisor — record resolved route templates on successful and failed requests.
- [x] Supervisor — install and verify Alloy, test a synthetic span and check Cloud delivery.
- [ ] Verify an authenticated add/search through the running Docker deployment and find the same trace in Tempo and Langfuse.

## Phase 2 • Memory operations

- [x] Stages agent and supervisor — sync and async add/search spans, stage timings, result counts and privacy tests.
- [ ] Validate stage coverage against actual provider, graph and storage operations.

## Follow-up

- [ ] TypeScript exporter parity and client correlation.
- [ ] Phase 3 — bounded operation, token and latency metrics and Grafana Cloud dashboards.
- [ ] Phase 4 — agent attribution, trace propagation and sanitized logs.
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
