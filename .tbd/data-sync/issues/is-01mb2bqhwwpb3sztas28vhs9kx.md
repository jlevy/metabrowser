---
type: is
id: is-01mb2bqhwwpb3sztas28vhs9kx
title: Align right edge of Files nav tally sizes with folder/file row sizes below
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T02:16:10.394Z
updated_at: 2026-12-30T03:18:50.023Z
started_at: 2026-12-30T02:16:25.778Z
closed_at: 2026-12-30T03:18:50.023Z
close_reason: "Merged in PR #1309"
resolution: null
duplicate_of: null
---
In the Files nav column, the right-aligned total file/ignored sizes in the tally band sit further right than the folder/file sizes in .tree-item rows below because their right padding/inset does not share the same padding token. Align the tally band's right edge with .tree-item rows cleanly and pin the right-edge alignment invariant in Chrome/CSS tests.
