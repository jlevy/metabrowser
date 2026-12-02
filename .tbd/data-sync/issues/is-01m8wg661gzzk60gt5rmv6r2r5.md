---
type: is
id: is-01m8wg661gzzk60gt5rmv6r2r5
title: Make navigation metadata waits and retries terminate by construction
kind: bug
status: in_progress
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1021
    at: 2026-12-02T23:11:17.289Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-02T23:07:13.839Z
updated_at: 2026-12-02T23:11:17.290Z
started_at: 2026-12-02T23:07:14.606Z
---
A request that cannot settle must release the visible loading state and any shared work queue. Give ordinary interactive metadata and refresh acknowledgements a shared bounded transport policy, preserve the ownership of existing server work and large comparison reads, and retry the failed operation. Cover real transport abort, cached data, queued work, and Retry with production-controller replays.
