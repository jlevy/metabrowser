---
type: is
id: is-01m906zvq9gy8cdtya9745jvwj
title: Investigate focused stack navigation dropping the selected PR row
kind: bug
status: closed
priority: 1
version: 9
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47307422194/job/144954014356
    at: 2026-12-04T09:43:49.185Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1072
    at: 2026-12-04T09:50:11.033Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1072#pullrequestreview-6187207080
    at: 2026-12-04T10:18:23.037Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1072#issuecomment-7408750041
    at: 2026-12-04T10:28:31.984Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47318987045
    at: 2026-12-04T11:00:11.742Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T09:43:27.208Z
updated_at: 2026-12-04T11:00:12.153Z
started_at: 2026-12-04T09:43:48.731Z
closed_at: 2026-12-04T11:00:12.153Z
close_reason: "Merged in #1072; exact source passed PR CI and main push CI 47318987045."
resolution: null
duplicate_of: null
---
Main CI 47307422194 Chrome on Python 3.12 moved the route to /pull/8 and the filter to All, but the selected sidebar row stayed absent and lost focus. Compare with existing nav reveal issues, identify the exact cause, and preserve the focused-row assertions before release.

## Notes

Pinned main 897408e2 observed a missing selected Pulls row after focused stack navigation in Chrome job 144954014356. Local exact Chrome case passed once. Astra deterministically reproduced a matching production-controller failure: All top catalog generation 1, second window generation 2, selected PR absent and focus on body until the first 30-second poll. Reproduction harness in workspace .bench/stack-focus/reproduce.cjs. The original CI log lacks the generation values. Implement a single live immediate top refresh per pending seek and preserve source/filter/epoch and focus ownership. Add browserless coverage for success and repeated mismatch.
