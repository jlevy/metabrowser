---
type: is
id: is-01m92d6aqrfjc6gqzqc9kqq0vb
title: Authenticate and review the fixed eight-host CLI qualification
kind: task
status: in_progress
priority: 1
version: 9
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
created_at: 2026-12-05T06:10:19.511Z
updated_at: 2026-12-05T23:41:09.880Z
started_at: 2026-12-05T06:10:20.239Z
---
Complete independent replay of the preregistered 448-arm study on the exact candidate, including every hard budget, the installed-wheel backend comparison, and explicit disposition of experiment 152. Retain authenticated archives and commit the experiment and regenerated report. The user reviews the exact release source before tagging or publishing.

## Notes

Original fixed eight-host study admitted 442 of 448 prespecified slots. Both analyses agree on all four equivalence decisions and 30 complete same-build controls. The admitted held arm at 598 ms versus 350 ms keeps the absolute gate failed. Evidence-only draft #1105 pins both the original preregistered analyzer hash and current portable replay, and each numerical result reproduces byte-for-byte. Exact head 9d428627 passed all 372 storage tests, all three live guided steps with the pinned wheel, and CI 47495921572 including lint and ci-ok. Leave CLI qualification open; the evidence draft records the hold.

Exact existing first-row tail replay 84173a8d shows one held-only breach in 126 observed pairs. One of eight hosts had the miss at 23–24 admitted starts per host. Conditional exact 95% host-horizon interval is 0.3%–52.7%, not a per-start estimate. Thirty same-build first-row control pairs had median chronological difference 6ms, observed −48 to +37ms. The 350ms threshold came from five quiet runs and a 1.1 multiplier, and originally fenced 9–34-second .gitignore pre-walks. Illustrative any-miss design sensitivity and useful-visible-row objective prepared prospectively. No threshold or archived verdict change.
