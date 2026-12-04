---
type: is
id: is-01m8zqesmdszc44xhhay37dbpt
title: Refresh live session membership and order without interrupting reading
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - design
dependencies: []
parent_id: is-01m8zqcd9z8e3vdwz1r5sycrc1
hold: null
hold_until: null
created_at: 2026-12-04T05:11:59.373Z
updated_at: 2026-12-04T05:26:37.715Z
started_at: 2026-12-04T05:26:37.714Z
---
Invalidate catalog and chooser results when indexed live activity changes. Refresh when safe, retain focus, and offer an explicit refresh if the reader is navigating results or has loaded multiple pages. Verify a session discovered after the initial load.
