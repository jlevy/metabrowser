---
type: is
id: is-01m90c15gsnb1v75nz3w91v3cg
title: Attribute CLI 0.17.0 browser timing regressions from exp-149
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T11:11:32.887Z
updated_at: 2026-12-04T11:17:26.931Z
started_at: 2026-12-04T11:17:26.929Z
---
Exp-149 reports repeat paired crossings for time to first byte (3 of 5) and interaction p95 (2 of 5), despite passing absolute browser budgets. Preserve the release hold, attribute the stages with controlled instrumentation, and make a focused runtime change only if evidence supports it.
