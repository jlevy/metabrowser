---
type: is
id: is-01m8hrw28tgp0wwd2bz3hzjtrw
title: Offer a bounded explicit Load more action for large Values files
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/935
    at: 2026-11-28T19:23:58.448Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hq9ytcgazb26e0t6v5navr
hold: null
hold_until: null
created_at: 2026-11-28T19:07:20.713Z
updated_at: 2026-11-28T19:36:29.187Z
started_at: 2026-11-28T19:08:37.059Z
closed_at: 2026-11-28T19:36:29.185Z
close_reason: "Verified bounded continuation on the real inventory and in hosted CI for reviewed, merge-ready Metabrowser PR #935."
resolution: null
duplicate_of: null
---
Reuse the shared partial-content control. Keep the default YAML parse window small, allow one revision-pinned expanded read only after user action, render a whole document only within the expanded bounds, and retain a readable preview on failed expansion.
