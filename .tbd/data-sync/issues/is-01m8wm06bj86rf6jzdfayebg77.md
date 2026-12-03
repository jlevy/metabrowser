---
type: is
id: is-01m8wm06bj86rf6jzdfayebg77
title: Main CI unit shard exceeds its seven-minute job deadline
kind: bug
status: in_progress
priority: 1
version: 7
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-03T00:13:51.858Z
updated_at: 2026-12-03T01:22:41.077Z
started_at: 2026-12-03T01:22:41.076Z
---
Main run 46997830716 at ff8e2b24 had all other jobs pass and the Python 3.12 unit shard 2/2 cancelled past 99% without a failing test at its seven-minute deadline. Retry the shard once to distinguish a transient runner slowdown from insufficient headroom. If it recurs use test timings to balance the shard or fix the slow case.

## Notes

The targeted retry of 47002863735 attempt 2 on 4ebd788 passed and main recovered. The full reviewed error-handling stack then merged at 273f278. Both recent main cancellations were observed at 99% with no failing assertion. Keep the timing evidence for rebalancing if repeatable; no product or workflow change was needed for this merge.

The first cancellation was the 3.12 unit 2/2 shard of run 46997830716 at ff8e2b24. It passed in 4m19s on the targeted rerun. The failing attempt spent about 101 seconds on Python installation. The second cancellation was 3.14t unit 1/2, job 143901709093. Setup was prompt and tests still reported steady progress at the deadline. Astra measured a median of 375.5s and p90 of 384s for ten recent successful 3.14t shard 1 jobs. The largest contributor was tests/test_github_pulls.py at roughly 282–284s of summed file time versus a checked-in 153.49s weight. The two cancellations do not establish a stuck test. Reassess the shard’s measured weights or file layout if this recurs.
