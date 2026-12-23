---
type: is
id: is-01mahwxfd0hrsd1g2jpezzsdk5
title: Render operational status, Details, and advisories on /pulls wide-row page (pulls-page.js)
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T16:49:24.895Z
updated_at: 2026-12-23T17:49:33.122Z
started_at: 2026-12-23T17:34:43.684Z
closed_at: 2026-12-23T17:49:33.122Z
close_reason: Implemented in Phase 1 Layer 2 (stack/err-p1-2-mandatory-details-and-surfaces)
resolution: null
duplicate_of: null
---
src/metabrowser/builtin_plugins/github/pulls-page.js currently reads model.countSummary and model.connection?.refreshing but ignores model.operation, model.connection.text, and model.advisory, leaving /pulls silent on refresh errors. Mount shared mountOperationalStatus (with mandatory Details) and advisory rendering on /pulls.
