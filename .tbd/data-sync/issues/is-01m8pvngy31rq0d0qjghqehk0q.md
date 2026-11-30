---
type: is
id: is-01m8pvngy31rq0d0qjghqehk0q
title: Make native changelog fragments pass the shared footer and bullet gates
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8prfpfpdnhs7efxfnfjjw4w
hold: null
hold_until: null
created_at: 2026-11-30T18:32:24.246Z
updated_at: 2026-11-30T18:37:31.473Z
started_at: 2026-11-30T18:37:31.471Z
---
Astra finding B1 at d420503bddffbc0c798ac75b7bf15b03e24ae8d8. A valid bullet-only app fragment passes changelog parsing and fails public hygiene because only the root queue is exempt from the common-doc footer. Share the queue classifier so both fragment sets are exempt and both queue READMEs retain their footers. Verify true reproduction, focused tests, full gate, and exact-head re-review.
