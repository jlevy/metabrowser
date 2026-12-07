---
type: is
id: is-01m92d6aqrfjc6gqzqc9kqq0vb
title: Authenticate and review the fixed eight-host CLI qualification
kind: task
status: closed
priority: 1
version: 11
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47485900963
    at: 2026-12-05T06:10:25.366Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47484951351
    at: 2026-12-05T06:10:25.367Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47484928889
    at: 2026-12-05T06:10:25.367Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1105
    at: 2026-12-05T07:32:20.473Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91csrmfcsgv86p7ajscgbnj
child_order_hints:
  - is-01m92gg1nnp78qwkz3zsqkk99w
hold: null
hold_until: null
review: null
created_at: 2026-12-05T06:10:19.511Z
updated_at: 2026-12-07T01:01:02.856Z
started_at: 2026-12-05T06:10:20.239Z
closed_at: 2026-12-07T01:01:02.856Z
close_reason: "Owner waived the exp-153 single-run 598 ms VM stall hold (2026-12-06): no statistically significant regression vs CLI 0.16.0 (0.17.0 improves startup CSS server time, FCP, and walk time; the single 598 ms outlier on h08-u04-s3 was a 270.4 ms pre-request loopback stall)."
resolution: null
duplicate_of: null
---
Complete independent replay of the preregistered 448-arm study on the exact candidate, including every hard budget, the installed-wheel backend comparison, and explicit disposition of experiment 152. Retain authenticated archives and commit the experiment and regenerated report. The user reviews the exact release source before tagging or publishing.

## Notes

PR #1105 (head 9d428627, formal Review A approved, CI 47495921572 green) merged into main via merge commit preserving pre-deviation 5f813be5. CLI 0.17.0 qualification remains open on the 598 ms vs 350 ms hold pending owner disposition.
