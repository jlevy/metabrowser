---
type: is
id: is-01m8pqmcefz86z9nwccn7xfsj3
title: "Spike: GUI demo videos in explorations/gui-demo (Chrome experiments 1-3)"
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
delegate: claude-code@spud10
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-11-30T17:21:52.590Z
updated_at: 2026-12-27T15:42:12.137Z
started_at: 2026-11-30T17:21:55.736Z
---
Build explorations/gui-demo/: Chrome driver over raw CDP, injected helper, event track, two cameras compared, frame-stepped stage compositor (synthetic cursor, ripples, key badges, captions, zoom), borrowed cli-animate profiles/typing/verify, first video out/quick-chrome.mp4. Plan: docs/project/research/research-2026-11-29-gui-demo-videos.md (PR #979). Native experiments 4-7 follow with the user present.

## Notes

Chrome experiments 1-3 done on draft PR https://github.com/jlevy/metabrowser/pull/987 (stack #988 over #979). Video passes all 8 verify checks. exp1 pass; exp2: screencast latency ratio 1.002 (pass), cadence 3-5 missed frames in 180 ms slide (fail), stepping not repeatable. Next: native experiments 4-7 (ScreenCaptureKit window camera; in-process NSEvent host on WebKitDriver), which need the user present for a Screen Recording grant.
