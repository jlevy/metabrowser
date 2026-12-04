---
type: is
id: is-01m9110ermmp83qjx9y4gcstqg
title: Validate every installed-build pair and retain recency evidence
kind: bug
status: closed
priority: 1
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1077
    at: 2026-12-04T17:20:27.808Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m90c164k7yv0nj7m73ssxfkz
child_order_hints:
  - is-01m911ds7qs4txb213jfsdxg9z
hold: null
hold_until: null
review: null
created_at: 2026-12-04T17:18:09.684Z
updated_at: 2026-12-04T17:34:41.751Z
started_at: 2026-12-04T17:18:52.396Z
closed_at: 2026-12-04T17:34:41.735Z
close_reason: "Merged #1077 at 5abc194e6 after exact-head CI and independent senior, follow-up, and correctness reviews; later pair divergence now fails qualification."
resolution: null
duplicate_of: null
---
The release comparator reports timings from all repeats but only validates final rows and tallies from pair one. Validate every pair and retain the raw final tally and clock bounds. Preserve backend latency limits and record the exp-149 hold independently.
