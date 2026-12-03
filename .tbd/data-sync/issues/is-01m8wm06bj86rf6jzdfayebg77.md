---
type: is
id: is-01m8wm06bj86rf6jzdfayebg77
title: Main CI unit shard exceeds its seven-minute job deadline
kind: bug
status: open
priority: 1
version: 4
labels: []
dependencies: []
created_at: 2026-12-03T00:13:51.858Z
updated_at: 2026-12-03T01:04:41.603Z
---
Main run 46997830716 at ff8e2b24 had all other jobs pass and the Python 3.12 unit shard 2/2 cancelled past 99% without a failing test at its seven-minute deadline. Retry the shard once to distinguish a transient runner slowdown from insufficient headroom. If it recurs use test timings to balance the shard or fix the slow case.

## Notes

Main 46997830716 at ff8e2b24 lost the Python 3.12 unit 2/2 shard at the seven-minute deadline with no reported failing test. A targeted rerun passed in 4m19s and main recovered. Main 47002863735 at 4ebd788 hit the same deadline in Python 3.14t unit 1/2 (job 143901709093). Treat as the known job-deadline issue and retry that shard once after the run finishes. Investigate repeated timing pressure before changing limits or shard weights.

Astra reviewed exact runner logs. The previous 3.12 job lost about 101 seconds to Python installation. This 3.14t job had prompt setup and reached 99% without an assertion before cancellation. Ten recent successful 3.14t shard 1 jobs had median 375.5 seconds and p90 384 seconds. GitHub pull tests used about 282–284 seconds of summed file time on two successful jobs versus a 153.49-second stored weight. That identifies a candidate for measuring and splitting if the issue recurs. It does not establish a stuck test or require a workflow change in the release.
