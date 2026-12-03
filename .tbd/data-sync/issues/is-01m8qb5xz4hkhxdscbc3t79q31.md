---
type: is
id: is-01m8qb5xz4hkhxdscbc3t79q31
title: Keep long runtime paths readable in native Settings
kind: bug
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T01:14:26.718Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
review: null
created_at: 2026-11-30T23:03:30.505Z
updated_at: 2026-12-03T06:13:24.512Z
started_at: 2026-11-30T23:03:41.936Z
closed_at: 2026-12-03T06:13:24.511Z
close_reason: "Readable selectable runtime paths shipped in #1029, atomic merge d0e2e37. Exact real-window regressions passed."
resolution: null
duplicate_of: null
---
Use a consistent single-line path treatment in Setup and Check Setup with middle truncation only when needed. Make the full path available for selection or copying, accessible, and readable as the window grows. Preserve wrapping for ordinary explanatory text.

## Notes

Implemented and independently reviewed at 6abf839f. Real AppKit tests show path fields
stay on one line, expand when resized, preserve the accessible full value, and copy
exact text through a private pasteboard.
Verified in the same 13-test suite and installed development app build d7d8eb09. Guide
ready for the dependent PR.

2026-12-03 release preparation: focused path layout published with mb-bb0d in formal
stacked draft https://github.com/jlevy/metabrowser/pull/1029, exact
64ce97941e7b44c0e43825db6b160d136ac45c7e above unchanged #1000
b254b186fbefe50199b834ea6caeca0c4ae6f271. PathText uses the authoritative safe display
consistently for its single-line selectable value, tooltip and accessibility.
Real AppKit tests cover minimum-size full selection/copy and both report modes; literal
visible-Unicode and invisible-character cases plus old/nil/pending/replacement command
payloads passed. Independent exact-source review clear.
Native47008925055 and primary+stack 47008925217 attempt 2 green, including881Swift tests
and image qualification.
Existing mb-y7lw tooltip Chrome flake was retried once without source changes.
Keep in_progress until this layer merges; no deployment and no CLI release prerequisite.
