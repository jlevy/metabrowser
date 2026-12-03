---
type: is
id: is-01m8wnxw8xrpym0jdj2h3sp6qq
title: Clarify the Stack Overview warning while lower branches advance
kind: task
status: in_progress
priority: 2
version: 5
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8wnxvb7anx54t9d1z7j0v0m
hold: null
hold_until: null
created_at: 2026-12-03T00:47:33.147Z
updated_at: 2026-12-03T01:39:36.240Z
started_at: 2026-12-03T00:47:34.661Z
---
Say that the top branch lacks the latest revisions, that the overview can omit some changes, and keep links to each PR. Document when to update dependent branches and what the combined comparison can show. No change to file attribution or the CLI release cutoff.

## Notes

Draft PR https://github.com/jlevy/metabrowser/pull/1032 at 5129e14c over the landed #1028. Astra reviewed the warning and README guidance. Reader messages, docs discipline, and Stack Overview CLI golden passed after integration. Hosted CI run 47012727885 pending. Outside the CLI 0.16.0 release gate. Historical path attribution remains in parent mb-27ol.
