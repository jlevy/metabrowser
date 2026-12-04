---
type: is
id: is-01m90c164k7yv0nj7m73ssxfkz
title: Attribute exp-149 backend progress breach and live tally mismatch
kind: bug
status: in_progress
priority: 1
version: 6
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47319009552/artifacts/15834146475
    at: 2026-12-04T11:17:32.961Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
child_order_hints:
  - is-01m9110ermmp83qjx9y4gcstqg
  - is-01m911709a5g59d4d2jty4116f
hold: null
hold_until: null
created_at: 2026-12-04T11:11:33.522Z
updated_at: 2026-12-04T17:21:44.233Z
started_at: 2026-12-04T11:17:26.943Z
---
In exp-149 backend pair 4 returned 279.3ms progress latency against a 200ms limit. Pair 1 changed the live ignored-file tally from 174150 to 0 in addition to two expected registry fields. Isolate elapsed-clock corpus effects and request-loop scheduling without rewriting the recorded result.

## Notes

Astra checked exact candidate/baseline slot ordering. In pair 4 the two concurrent tally maxima each gain about 280 ms alongside a 56.7 to 279.3 ms progress maximum. Identical inventory provider code and no sustained deciding-metric shift neither establish nor exclude scheduler, GIL, GC or shared contention causes. Pair 1 third difference is the ignored live tally. A local synthetic proof against the production tally provider reused one unchanged ignored entry at the 90-second cutoff minus and plus one nanosecond. Live ignored 1 to 0, one-hour ignored 1 to 1, every other response key equal. Actual file mtimes and per-arm wall timestamps were not retained, so the observed corpus discrepancy stays unresolved. Retain future raw tallies and arm/sample epochs. Predefine an age-stable fixture for future comparisons without excluding recency checks.
