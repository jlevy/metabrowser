---
type: is
id: is-01m91ajs70sjj6zgbade90n23f
title: Widen the live token chart time window and align its input and output readings
kind: bug
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T20:15:00.146Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yr5x0x42rba6z349yhjg4n
child_order_hints:
  - is-01m91f2phsrkqt45sx63q3sk62
  - is-01m91kjfxb3er1779scmqymxnd
hold: null
hold_until: null
review: null
created_at: 2026-12-04T20:05:27.390Z
updated_at: 2026-12-04T22:42:35.050Z
started_at: 2026-12-04T20:05:37.318Z
closed_at: 2026-12-04T20:33:16.313Z
close_reason: "Implemented in stacked PR #1091 at d61ff1d2e. Verified on real Codex and in Chrome, in both themes and at wide and narrow widths. CLI and browserless transcripts cover rate normalization, independent history, held-clock changes and stale replies."
resolution: null
duplicate_of: null
---
On the current Agents overview (formal stack #1064, top #1091), show more elapsed time with narrower bars and put input/output labels and quantities to the right of the diverging token plot, aligned with their plot halves. Keep five-second buckets, a truthful per-minute rate, and usable narrow layouts. Track exact CLI and mounted-widget evidence.

## Notes

Handed off to the named Codex session Spike real-time log viewing, receipt verified. Follow-ups mb-ujdl and mb-o6pn cover the chooser and model labels. Current release excludes this plugin work.
