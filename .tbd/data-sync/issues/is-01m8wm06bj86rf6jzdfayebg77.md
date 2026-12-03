---
type: is
id: is-01m8wm06bj86rf6jzdfayebg77
title: Main CI unit shard exceeds its seven-minute job deadline
kind: bug
status: closed
priority: 1
version: 11
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1031
    at: 2026-12-03T01:52:48.959Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47011350909
    at: 2026-12-03T01:52:48.960Z
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-03T00:13:51.858Z
updated_at: 2026-12-03T05:14:12.654Z
started_at: 2026-12-03T01:22:41.076Z
closed_at: 2026-12-03T05:14:12.653Z
close_reason: "Reviewed exact timeout-only #1031 qualified at 71ef4f603 with CI 47011350909 attempt 2 and landed at ad378b05b2186b7449e99bb79e05de29208fed1e after current main CI was green. Unit jobs retain full coverage, with a ten-minute measured budget."
resolution: null
duplicate_of: null
---
Main run 46997830716 at ff8e2b24 had all other jobs pass and the Python 3.12 unit shard 2/2 cancelled past 99% without a failing test at its seven-minute deadline. Retry the shard once to distinguish a transient runner slowdown from insufficient headroom. If it recurs use test timings to balance the shard or fix the slow case.

## Notes

The targeted retry of 47002863735 attempt 2 on 4ebd788 passed and main recovered. The full reviewed error-handling stack then merged at 273f278. Both recent main cancellations were observed at 99% with no failing assertion. Keep the timing evidence for rebalancing if repeatable; no product or workflow change was needed for this merge.

The first cancellation was the 3.12 unit 2/2 shard of run 46997830716 at ff8e2b24. It passed in 4m19s on the targeted rerun. The failing attempt spent about 101 seconds on Python installation. The second cancellation was 3.14t unit 1/2, job 143901709093. Setup was prompt and tests still reported steady progress at the deadline. Astra measured a median of 375.5s and p90 of 384s for ten recent successful 3.14t shard 1 jobs. The largest contributor was tests/test_github_pulls.py at roughly 282–284s of summed file time versus a checked-in 153.49s weight. The two cancellations do not establish a stuck test. Reassess the shard’s measured weights or file layout if this recurs.

The third case is main 273f278 run 47009263980, free-threaded Python shard 2/2 job 143922703737. Pytest finished with 5,749 passed and 67 skipped in 383.49 seconds, and each recorded cleanup step succeeded. The overall job still hit seven minutes. Astra measured a 403-second p90 across 11 recent successful comparable jobs. Draft #1031 at 71ef4f603 raises only the unit job budget to ten minutes and documents the evidence. The 134 workflow tests and checker passed; Astra cleared the exact code and guide. Exact hosted run 47011350909 is pending.

The exact #1031 CI run 47011350909 passed in attempt 2 after retrying only the separately timed-out admitted Git 2.56.1 job. PR is reviewed and ready. The admitted-Git deadline evidence is tracked independently in mb-klfd. Neither requires holding the product release.
