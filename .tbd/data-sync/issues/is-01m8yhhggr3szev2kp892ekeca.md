---
type: is
id: is-01m8yhhggr3szev2kp892ekeca
title: Accept Command-Plus as Zoom In in the native app
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1049
    at: 2026-12-03T18:22:38.151Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47172999226
    at: 2026-12-03T18:22:38.152Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
review: null
created_at: 2026-12-03T18:09:22.454Z
updated_at: 2026-12-03T19:33:49.127Z
started_at: 2026-12-03T18:10:22.802Z
closed_at: 2026-12-03T19:33:49.126Z
close_reason: "Merged #1049, exact AppKit keyboard tests and native CI passed. Installed verified Apple Silicon development build 6934, restarted the app and checked both restored managed servers."
resolution: null
duplicate_of: null
---
Keep Command-Equals available while honoring Command-Plus as produced by Command-Shift-Equals on a US keyboard. Preserve conventional Zoom Out and Actual Size, test AppKit event dispatch and responder changes, and check no double zoom.
