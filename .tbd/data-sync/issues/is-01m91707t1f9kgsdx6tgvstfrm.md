---
type: is
id: is-01m91707t1f9kgsdx6tgvstfrm
title: Align inline status chip text with neighboring text baselines
kind: bug
status: in_progress
priority: 2
version: 5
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
updated_at: 2026-12-04T19:43:25.814Z
started_at: 2026-12-04T19:02:55.069Z
---
The Merged pill in a pull request summary sits lower than adjacent Opened and merged metadata. Use a shared baseline treatment for chip-plus-text lines, preserve chip geometry and standalone usage, and verify the actual text baseline in Chrome for Merged and comparable states.

## Notes

PR #1089 senior Review A approved the original code. Hosted lint and a unit shard reached the production browserless parity validator and both failed one exact class-string assertion. Test-only a2a1dff48 now verifies the sole hidden sizing strut. All 113 parity/startup tests passed locally; startup transfer is 225,786 bytes, 5 under the unchanged gate. Await follow-up review and CI 47410776124.
