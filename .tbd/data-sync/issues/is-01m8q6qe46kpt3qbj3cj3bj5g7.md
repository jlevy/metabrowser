---
type: is
id: is-01m8q6qe46kpt3qbj3cj3bj5g7
title: Dock the Markdown table of contents earlier when the preview can fit it
kind: feature
status: in_progress
priority: 3
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/992
    at: 2026-11-30T22:29:07.034Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-30T21:45:41.253Z
updated_at: 2026-11-30T22:51:49.390Z
started_at: 2026-11-30T22:09:22.124Z
---
WebKit measures the current 75 rem boundary against the preview content box. A 1400 px window left a 1087 px preview with a 300 px navigator and a 13 px scrollbar gutter. Removing all 24 tables from the reported document did not change docking. A coordinated 70 rem prototype docked at a 1123 px preview, kept the 663 px prose measure, allowed a 707 px table, and had no preview overflow or rail overlap. Keep the KPress and Metabrowser breakpoints aligned. Preserve the table cap to the space beside the rail and keep overflow within the table.

## Notes

KPress #86 merged after all checks. Metabrowser #992 pins that commit for the 70 rem responsive layout and the Contents motion. Native WebKit and Chromium confirmed the rail reveal, drawer opening and closing, no outgoing drawer flash at the breakpoint, and Chromium reduced motion. The draft requires a packaged KPress release before distribution.
