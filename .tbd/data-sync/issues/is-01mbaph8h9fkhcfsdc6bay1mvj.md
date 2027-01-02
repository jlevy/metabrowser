---
type: is
id: is-01mbaph8h9fkhcfsdc6bay1mvj
title: "Layer 2: mb-backend/v1 protocol types, JSON conformance fixtures, and stdlib asyncio loopback client"
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels: []
dependencies:
  - type: blocks
    target: is-01mbaphbc4natfwzayb5fz9ghn
  - type: blocks
    target: is-01mbaphcn13n6m5tm4tc8wbp3e
parent_id: is-01mbaf7t3bp11bhmptync6d9mx
review: null
created_at: 2027-01-02T07:58:53.992Z
updated_at: 2027-01-02T18:07:32.798Z
closed_at: 2027-01-02T18:07:32.798Z
close_reason: "Implemented and verified in PR #1477 (Layer 2 of Stack #1482, CI green)."
resolution: null
duplicate_of: null
---
Implement src/metabrowser/backends/protocol.py, src/metabrowser/backends/client.py, and tests/fixtures/backend_protocol/: mandatory bearer auth off argv/URL, pre-mount unauthenticated 401 probe, peer (backend_id, instance_id) binding, outbound header allowlist, buffered v1 caps, 3xx/forbidden-header refusal, per-backend concurrency limiter, and circuit breaker.
