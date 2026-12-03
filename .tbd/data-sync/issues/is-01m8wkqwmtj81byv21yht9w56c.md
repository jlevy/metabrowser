---
type: is
id: is-01m8wkqwmtj81byv21yht9w56c
title: Keep Stack Overview totals visible and explain excluded members
kind: bug
status: closed
priority: 1
version: 6
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
review: null
created_at: 2026-12-03T00:09:19.767Z
updated_at: 2026-12-03T01:34:48.133Z
started_at: 2026-12-03T00:10:20.376Z
closed_at: 2026-12-03T01:34:48.132Z
close_reason: null
resolution: null
duplicate_of: null
---
Trading Stack Overview #1335 rendered the compact Pulls aggregate as an ellipsis because the visible estimated qualifier consumed the available width. The overview diff is available. Keep sidebar totals visible at supported widths, retain estimate context off the compact line, and explain that members are omitted when their changes are outside the top branch history.

## Notes

Draft #1028 at 5bae6410. Live 45-member diff 741 files; four genuine Git ancestry negatives confirmed exit 1. Chrome proved six-digit counts whole at 299 px and above, narrow one-line layout retains tooltip and accessibility. Existing compact and stack-page goldens, 46 route and Git tests, and six exact-head regressions passed. Astra cleared display, tri-state, v2 retained/manifest identity, and 409 handling. Hosted gate pending.

Initial hosted unit shard caught the tooltip copy syntax. Corrected in e4929ffc and integrated the merged error-handling stack at e7b53e57d on main 273f278. The existing rerere resolution matched the independently tested integration fixture. All 85 Git, reader-message and Chrome tests plus both stack goldens passed. Exact hosted run 47009699351 is queued. The separate vidtk warning follow-up is mb-82sm and carries no CLI release dependency.
