---
type: is
id: is-01m8q6qe46kpt3qbj3cj3bj5g7
title: Dock the Markdown table of contents earlier when the preview can fit it
kind: feature
status: closed
priority: 3
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/992
    at: 2026-11-30T22:29:07.034Z
  - kind: other
    url: https://github.com/jlevy/kpress/releases/tag/v0.3.12
    at: 2026-12-01T00:10:03.758Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-30T21:45:41.253Z
updated_at: 2026-12-01T00:10:08.964Z
started_at: 2026-11-30T22:09:22.124Z
closed_at: 2026-12-01T00:10:08.951Z
close_reason: null
resolution: null
duplicate_of: null
---
WebKit measures the current 75 rem boundary against the preview content box. A 1400 px window left a 1087 px preview with a 300 px navigator and a 13 px scrollbar gutter. Removing all 24 tables from the reported document did not change docking. A coordinated 70 rem prototype docked at a 1123 px preview, kept the 663 px prose measure, allowed a 707 px table, and had no preview overflow or rail overlap. Keep the KPress and Metabrowser breakpoints aligned. Preserve the table cap to the space beside the rail and keep overflow within the table.

## Notes

Merged in Metabrowser #992 at 234449b6 against released KPress 0.3.12. Independent senior review found two resize state issues, fixed by KPress #88 and Metabrowser 708ee8773, and confirmed both through Chromium. Independent package security review and all 19 hosted checks passed.
