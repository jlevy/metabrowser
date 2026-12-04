---
type: is
id: is-01m91as51e5pemn5f697zcb3fs
title: Choose the time represented by each speedometer bar
kind: feature
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T20:15:00.563Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yr5x0x42rba6z349yhjg4n
child_order_hints:
  - is-01m91kmwtkezvgj1227djr58jj
hold: null
hold_until: null
review: null
created_at: 2026-12-04T20:08:56.109Z
updated_at: 2026-12-04T22:43:53.810Z
started_at: 2026-12-04T20:13:46.973Z
closed_at: 2026-12-04T20:33:16.322Z
close_reason: "Implemented in stacked PR #1091 at d61ff1d2e. Verified on real Codex and in Chrome, in both themes and at wide and narrow widths. CLI and browserless transcripts cover rate normalization, independent history, held-clock changes and stale replies."
resolution: null
duplicate_of: null
---
Provide a bar-interval chooser with 5s, 10s, 30s, and 1m options on the live token speedometer. These choices set elapsed time in each bar, with accurate rates, visible window, and bounded live samples. Follow up in the Spike real-time log viewing Codex session, outside the current release.

## Notes

Astra reproduced a held interval read repainting the live meter after resume. The replacement cancels the held read, and the production-state transcript exercises a late reply. Empty-window accessibility text follows the chosen duration. The real Codex preview verified 10s shows a four-minute window while Model history remains at 15m.
