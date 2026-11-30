---
type: is
id: is-01m8pzjtc519y7a13v6g5rmap0
title: Add directory content operations and source-aware plugin views
kind: feature
status: in_progress
priority: 2
version: 4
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
updated_at: 2026-11-30T19:56:46.532Z
started_at: 2026-11-30T19:40:50.670Z
---
Expose bounded leased directory reads for both sources and route registered folder views through shared selection. This is the reusable prerequisite for the SoftSchema integration in #937.
