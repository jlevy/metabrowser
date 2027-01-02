---
type: is
id: is-01mbawenhdfj6hc8xjv259anme
title: Close read-to-encode single-flight handoff race in /api/catalog
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1483
    at: 2027-01-02T09:50:43.208Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
hold: null
hold_until: null
review: null
created_at: 2027-01-02T09:42:20.460Z
updated_at: 2027-01-02T10:08:49.768Z
started_at: 2027-01-02T09:42:30.697Z
closed_at: 2027-01-02T10:08:49.768Z
close_reason: "Merged #1483 to main: closed /api/catalog read-to-encode single-flight handoff race via _CatalogReadFlight synchronous handoff, split _catalog_checkpoint_version watermark + _CatalogEncodeFlight.advance, and deterministic loop-gated regression tests; Round-2 concurrency review approved."
resolution: null
duplicate_of: null
---
Fix production race introduced in #1462 (mb-wxrb): when a second /api/catalog caller completes _catalog_checkpoint after _read_catalog_identity commits _CATALOG_ETAG_BY_CHECKPOINT and pops _CATALOG_READ_IN_FLIGHT, while _encode_catalog_body is starting or in flight, api_catalog misses _CATALOG_BODY_CACHE and does not join _CATALOG_ENCODE_IN_FLIGHT, causing a duplicate full catalog read+hash. Fix structurally by registering waiter body-need on _CatalogReadFlight so _read_catalog_identity synchronously hands off to _CATALOG_ENCODE_IN_FLIGHT before releasing _CATALOG_READ_IN_FLIGHT, and having api_catalog join active _CATALOG_ENCODE_IN_FLIGHT on the known-ETag fast path. Sibling single-flight maps audited (server._ROLLUP_IN_FLIGHT, markdown_projection_worker._flights/_batch_flights, change_size._flights, code_analysis.cache, connectivity, tool_install, github.gh): all single-stage.

## Notes

PR #1483 (fix/catalog-read-encode-coalesce-race -> main)
