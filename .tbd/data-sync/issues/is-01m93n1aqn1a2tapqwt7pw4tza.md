---
type: is
id: is-01m93n1aqn1a2tapqwt7pw4tza
title: Trace macOS Source opening through response, WebKit tasks and paint
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47488914324/artifacts/15919744205
    title: Timed real production Source open diagnostic
    at: 2026-12-05T17:47:50.115Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-05T17:46:38.709Z
updated_at: 2026-12-05T17:47:50.116Z
started_at: 2026-12-05T17:47:48.974Z
---
Account for seven Source failures in exact native qualification, keeping the minified and 16 MiB opening findings distinct from low-duration scroll and older Load more gutter work (mb-dl7d). Reuse real-source phase and async-order archives. Trace request, response completion, callback dispatch, decode, renderer work, layout and frame. Establish a plausible fix from attributed time and confirm on a prospective fixed independent host/pair design.
