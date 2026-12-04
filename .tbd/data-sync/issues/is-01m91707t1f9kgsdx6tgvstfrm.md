---
type: is
id: is-01m91707t1f9kgsdx6tgvstfrm
title: Align inline status chip text with neighboring text baselines
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1089
    at: 2026-12-04T19:31:34.640Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m9186qegxafnveks9cm1z78a
hold: null
hold_until: null
created_at: 2026-12-04T19:02:54.016Z
updated_at: 2026-12-04T19:31:34.641Z
started_at: 2026-12-04T19:02:55.069Z
---
The Merged pill in a pull request summary sits lower than adjacent Opened and merged metadata. Use a shared baseline treatment for chip-plus-text lines, preserve chip geometry and standalone usage, and verify the actual text baseline in Chrome for Merged and comparable states.
