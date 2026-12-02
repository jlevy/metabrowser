---
type: is
id: is-01m8pzjtc519y7a13v6g5rmap0
title: Add directory content operations and source-aware plugin views
kind: feature
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-30-directory-content-for-plugins.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/937
    at: 2026-11-30T19:56:46.518Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8cst8y0jqwef2tg9smftat0
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-30T19:40:49.924Z
updated_at: 2026-11-30T21:07:15.120Z
started_at: 2026-11-30T19:40:50.670Z
closed_at: 2026-11-30T21:07:15.119Z
close_reason: "Merged as Metabrowser #937 after exact-head hosted CI, local make verify, and working-tree and pinned-collection acceptance."
resolution: null
duplicate_of: null
---
Expose bounded leased directory reads for both sources and route registered folder views through shared selection. This is the reusable prerequisite for the SoftSchema integration in #937.
