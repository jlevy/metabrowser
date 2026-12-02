---
type: is
id: is-01m8wbtvy5zncwsb879cv5b6m3
title: Report Pulls refresh failures through shared operational status and logs
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/design-system.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qpz55dg7wmd9d9528g1e2c
hold: null
hold_until: null
created_at: 2026-12-02T21:51:08.741Z
updated_at: 2026-12-02T22:40:23.375Z
started_at: 2026-12-02T21:53:10.434Z
---
Distinguish temporary pull-list refresh failures from advisories about the document or pull request. Keep the last usable list, map typed failure causes to concise copy and an available remedy in shared navigation status, and record bounded structured diagnostics in the existing operational event log. Check the live kpress failure and pin the visible state, reset behavior, and emitted event in existing CLI and browserless goldens.

## Notes

Draft PR: https://github.com/jlevy/metabrowser/pull/1022

Published head 64d7becec7321517dc802c7bd483e50675d1c9bc includes the focused fix f8d4146be and clean integration of main 7f8652646. The shared lazy navigation footer keeps cached rows usable, preserves Retry focus, and separates content advisories. Backend refresh completion and browser-only request failures use the existing correlated JSONL event log.

Fresh focused suite: 413 passed. Both UI goldens: 10 commands passed. Startup: 225,777 bytes, 14 bytes under budget. The unchanged UI source also passed the narrow/wide light/dark Chrome regression. Hosted CI run 46986669603 and independent review remain required; keep draft and leave merge priority to #1017.
