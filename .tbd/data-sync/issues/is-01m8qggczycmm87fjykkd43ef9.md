---
type: is
id: is-01m8qggczycmm87fjykkd43ef9
title: Verify current main and the CLI release choice before the first macOS alpha
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
created_at: 2026-12-01T00:36:36.477Z
updated_at: 2026-12-01T00:38:20.821Z
started_at: 2026-12-01T00:38:20.816Z
---
Rehearse the first app from current merged main plus the reviewed stability candidates. Compare the published CLI and the integrated wheel in an isolated native runtime and cached collection smoke. Determine which fixes can ship as a patch under the app-contract version gate and which product capabilities need the next minor. Preserve the installed preview and global CLI during the rehearsal.
