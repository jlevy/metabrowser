---
type: is
id: is-01mappvjykq0yf1sgjxap80h0n
title: Audit all views so breathing loading skeletons only render while work is actively in flight
kind: task
status: closed
priority: 2
version: 10
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
child_order_hints:
  - is-01mapsx00fgwh7patga13y98gr
  - is-01mapsx0mzdns654gxeje07ma9
  - is-01mapsx1b61c50znpfpxngc769
  - is-01mapsx1zksgc75fd40pme0z5n
hold: null
hold_until: null
created_at: 2026-12-25T13:39:43.698Z
updated_at: 2026-12-27T15:41:46.794Z
started_at: 2026-12-25T14:19:18.014Z
closed_at: 2026-12-25T18:28:31.262Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1233
resolution: null
duplicate_of: null
---
Systematically verify describeRepoStanding, repo-pulse-panel, pull-page, pulls-panel, object-list, pulse-view, activity-view, and contributors-view never render breathing loading skeletons on terminal, paused, or format-error states.

## Notes

Audit describeRepoStanding (static/view-header.js:586), repo-pulse-panel.js (metaPending line ~1047), pull-page.js, pulls-panel.js (listStatus line ~4751), object-list.js (renderSkeletons line ~1221), pulse-view.js, activity-view.js, and contributors-view.js. Ensure mb-loading-block / recent-loading / tally-pending / row skeletons ONLY render when an actual request/job is actively in flight — never on paused, failed, rate-limited, or newer_cache/unknown_cache states.
