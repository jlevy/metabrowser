---
type: is
id: is-01m8k5g17sdwc8vm846x0tszt9
title: Refine Values disclosure, previews, and notice actions
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960
    at: 2026-11-29T08:19:47.224Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T08:07:12.361Z
updated_at: 2026-11-29T08:19:48.246Z
started_at: 2026-11-29T08:08:22.893Z
---
Make a branch preview and chevron one flat toggle. Draw bounded format-aware previews independently of inline expansion, use muted field labels and counts, and share the notice action layout with View Source.

## Notes

PR #960 implements the flat preview disclosure, independent format-aware projection, muted field labels, and shared notice actions. Chrome, 72 projection tests, CLI and UI goldens, SDK behavior checks, and a native server preview passed. Exact local make verify and hosted PR CI are running.
