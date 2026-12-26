---
type: is
id: is-01masb0zvfhev72ytkccf1kzxw
title: "Test race: the automatic stacks ask made no gh call in test_github_gh_lanes"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-26T14:10:41.134Z
updated_at: 2026-12-26T14:10:41.134Z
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
