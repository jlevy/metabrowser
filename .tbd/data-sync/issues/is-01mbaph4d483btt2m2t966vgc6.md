---
type: is
id: is-01mbaph4d483btt2m2t966vgc6
title: "Decision: stdlib asyncio HTTP/1.1 client in core instead of adding runtime HTTP dependency"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels:
  - decision
  - tentative-decision
dependencies: []
parent_id: is-01mbaf78h4wzpzbhjtthx91j82
review: pending
review_changed_at: 2027-01-02T07:58:51.544Z
created_at: 2027-01-02T07:58:49.763Z
updated_at: 2027-01-02T07:58:51.544Z
---
Options: (A) implement src/metabrowser/backends/client.py on Python stdlib asyncio (open_connection) with zero new runtime dependencies; (B) add httpx to pyproject.toml runtime dependencies under SUPPLY-CHAIN-SECURITY.md.

## Notes

Tentative decision (Option A): implement the loopback HTTP/1.1 backend and control client directly on stdlib asyncio to keep core runtime dependencies zero-growth and maintain full control over allowlist headers, buffered byte caps, 3xx refusal, and deadline enforcement.
