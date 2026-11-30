---
type: is
id: is-01m8pvngy31rq0d0qjghqehk0q
title: Make native changelog fragments pass the shared footer and bullet gates
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/990
    at: 2026-11-30T21:12:47.474Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8prfpfpdnhs7efxfnfjjw4w
hold: null
hold_until: null
created_at: 2026-11-30T18:32:24.246Z
updated_at: 2026-11-30T21:29:48.477Z
started_at: 2026-11-30T18:37:31.471Z
closed_at: 2026-11-30T21:29:48.477Z
close_reason: "Merged in PR #990 after the full local gate, independent Astra review, guided review verification, and green GitHub CI and macOS checks."
resolution: null
duplicate_of: null
---
Astra finding B1 at d420503bddffbc0c798ac75b7bf15b03e24ae8d8. A valid bullet-only app fragment passes changelog parsing and fails public hygiene because only the root queue is exempt from the common-doc footer. Share the queue classifier so both fragment sets are exempt and both queue READMEs retain their footers. Verify true reproduction, focused tests, full gate, and exact-head re-review.

## Notes

Reproduced the footer failure for a valid native bullet fragment and the documented direct-script ModuleNotFoundError. The correction shares queue constants and is_fragment between lint and the documentation hygiene check, keeps both README footers required, and points the sole scripted example at the existing Makefile module invocation. Post-fix module check and 90 focused tests passed. Astra verified both corrections in the staged four-file diff. Final full make verify is running before commit and PR.
