---
type: is
id: is-01m8zqesmdszc44xhhay37dbpt
title: Refresh live session membership and order without interrupting reading
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - design
dependencies: []
parent_id: is-01m8zqcd9z8e3vdwz1r5sycrc1
hold: null
hold_until: null
review: null
created_at: 2026-12-04T05:11:59.373Z
updated_at: 2026-12-04T05:30:59.679Z
started_at: 2026-12-04T05:26:37.714Z
closed_at: 2026-12-04T05:30:59.678Z
close_reason: Remediated and verified in the local viewer audit; see the parent Astra review for evidence.
resolution: null
duplicate_of: null
---
Invalidate catalog and chooser results when indexed live activity changes. Refresh when safe, retain focus, and offer an explicit refresh if the reader is navigating results or has loaded multiple pages. Verify a session discovered after the initial load.
