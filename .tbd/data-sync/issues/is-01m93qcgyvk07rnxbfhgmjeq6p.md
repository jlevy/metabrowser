---
type: is
id: is-01m93qcgyvk07rnxbfhgmjeq6p
title: Diagnose cold Agents usage fixture timeout in hosted Chrome
kind: bug
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47551166415/job/145771262952
    title: Layout layer before-navigation fixture timeout
    at: 2026-12-05T18:31:44.501Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1085
    at: 2026-12-05T18:34:14.819Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555476470
    title: Layout layer CI passed on fixture fix
    at: 2026-12-05T19:00:56.099Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91e6gn5fm6ct2sx3z0f44h4
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:27:42.682Z
updated_at: 2026-12-05T19:00:56.889Z
started_at: 2026-12-05T18:28:11.797Z
closed_at: 2026-12-05T19:00:56.888Z
close_reason: The layout layer now checks catalog and fixture readiness before navigation. The focused local Chrome run and exact hosted CI on fbcfba777 both passed.
resolution: null
duplicate_of: null
---
CI run 47551166415 on the #1085 layout layer timed out in the Agents Usage fixture before browser navigation. Record per-attempt coverage and request phase, identify the cause, and verify the owning layer in Chrome. The captured job is 145771262952.

## Notes

Reproduced the exact #1085 scenario locally with the catalog readiness fix. The prior hosted run spent its 40-second fixture deadline before navigation. The owning layer now waits on the existing synchronous catalog route, checks both metered sources, and reports the request phase and a bounded log on failure. Focused headless Chrome passed in 73.94 seconds. Retain for qualification on the fresh head.
