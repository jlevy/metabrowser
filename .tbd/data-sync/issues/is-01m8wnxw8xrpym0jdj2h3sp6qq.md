---
type: is
id: is-01m8wnxw8xrpym0jdj2h3sp6qq
title: Clarify the Stack Overview warning while lower branches advance
kind: task
status: closed
priority: 2
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1032
    at: 2026-12-03T01:46:38.789Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47012727885
    at: 2026-12-03T01:46:38.790Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8wnxvb7anx54t9d1z7j0v0m
hold: null
hold_until: null
review: null
created_at: 2026-12-03T00:47:33.147Z
updated_at: 2026-12-03T05:34:10.416Z
started_at: 2026-12-03T00:47:34.661Z
closed_at: 2026-12-03T05:34:10.415Z
close_reason: "Astra-reviewed PR #1032 merged at 14d9e3ee after exact passing CI with Chrome and a current green main; historical path attribution remains in mb-27ol."
resolution: null
duplicate_of: null
---
Say that the top branch lacks the latest revisions, that the overview can omit some changes, and keep links to each PR. Document when to update dependent branches and what the combined comparison can show. No change to file attribution or the CLI release cutoff.

## Notes

Draft PR #1032 at 5129e14c over the landed #1028. Astra reviewed the warning and reader guidance. Reader messages, docs discipline, and Stack Overview CLI golden passed after integration; hosted CI run 47012727885 passed. Keep outside the CLI 0.16.0 release gate. Historical path attribution remains in parent mb-27ol.
