---
type: is
id: is-01mb6hh4095y60hnzszpv5p29h
title: Add core NDJSON ProgressiveCache, ProgressReporter, and TimedGZipMiddleware streaming support
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-31-progressive-plugin-tallies.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies: []
parent_id: is-01mb6hh2g9yxpj7yvt3nc1tjwq
hold: null
hold_until: null
created_at: 2026-12-31T17:14:28.744Z
updated_at: 2027-01-01T20:47:55.480Z
started_at: 2027-01-01T20:47:55.479Z
---

## Notes

Design review (2027-01-01): override send_with_compression on _TimedGZipResponder (do not alter GZipMiddleware.__call__); test with Accept-Encoding: gzip; add line-by-line application/x-ndjson decoding + normalize_payload in cli/api_cli.py + cli/asgi_client.py; separate ProgressiveCache coalesced progress mailbox from ordered batch/terminal delivery and define fresh=True superseding + synchronous disconnect cleanup.
