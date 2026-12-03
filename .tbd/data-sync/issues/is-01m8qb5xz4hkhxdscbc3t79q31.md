---
type: is
id: is-01m8qb5xz4hkhxdscbc3t79q31
title: Keep long runtime paths readable in native Settings
kind: bug
status: in_progress
priority: 2
version: 4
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
created_at: 2026-11-30T23:03:30.505Z
updated_at: 2026-12-03T01:14:26.719Z
started_at: 2026-11-30T23:03:41.936Z
---
Use a consistent single-line path treatment in Setup and Check Setup with middle truncation only when needed. Make the full path available for selection or copying, accessible, and readable as the window grows. Preserve wrapping for ordinary explanatory text.

## Notes

Implemented and independently reviewed at 6abf839f. Real AppKit tests show path fields stay on one line, expand when resized, preserve the accessible full value, and copy exact text through a private pasteboard. Verified in the same 13-test suite and installed development app build d7d8eb09. Guide ready for the dependent PR.
