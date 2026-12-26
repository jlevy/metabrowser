---
type: is
id: is-01masb0zvfhev72ytkccf1kzxw
title: "Test race: the automatic stacks ask made no gh call in test_github_gh_lanes"
kind: bug
status: in_progress
priority: 2
version: 2
labels: []
dependencies: []
created_at: 2026-12-26T14:10:41.134Z
updated_at: 2026-12-26T17:32:28.625Z
---
tests/test_github_gh_lanes.py::test_each_kind_of_work_records_the_lane_it_serves failed once in CI
(run 51958020606, unit 3.13 3/5, on 0743923d0): the automatic stacks ask made no gh call, so
_expect said "the step asked gh nothing".

Known: 3/3 pass on 71b88c372 and on 0743923d0, 16/16 pass on 71b88c372 eight at once; no other
failed oo-* run of ci.yml shows it. Pull request 1251 changes neither the test nor pull_stacks.py.
Not known: the cause. refresh_wanted(retry=False) can say no for a rate hold, an offline host in
backoff (one gh call that fails as a network error marks it), a snapshot already fresh (the warm-up
after a prefetch, pull_prefetch.warm_offline_caches), or the budget.
Next: print the stacks ask's answer and the host's state in the assertion, then rerun.

## Notes

Cause found (2026-12-26). tests/test_layer5_budget_slots_warming.py::test_online_warming_populates_statuses_stacks_members_and_labels_and_skips_when_offline replaces pull_stacks.read_stacks while warm_offline_caches makes the process's first import of pull_stacks_route. That module does `from ...pull_stacks import read_stacks`, so it keeps the stand-in after monkeypatch puts the original back, and every later test in that xdist worker reads the stand-in's one saved stack: the automatic ask is "not_due" (test_github_gh_lanes) and a first read has reason None (test_cli_github_stacks_golden).

It depends on which files share a worker and in what order, which is why it came and went. Forced: running the three files in one process fails both tests every time; with the route imported at the top of the warming test they pass. A test fault only; no product code is wrong. The test came with d53cf08fa (the offline work stack, pull request 1243), and the fix is in pull request 1251.

Seen in CI runs 51958020606 and 51980672562 (gh_lanes) and 51980673169 (stacks golden).
