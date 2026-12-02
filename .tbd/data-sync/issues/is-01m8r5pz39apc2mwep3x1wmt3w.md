---
type: is
id: is-01m8r5pz39apc2mwep3x1wmt3w
title: Make the rolling prefetch lane test assert the scheduled work
kind: bug
status: closed
priority: 1
version: 10
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46590343116/job/142446488843
    at: 2026-12-01T06:47:55.967Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46601101569/job/142482324228
    at: 2026-12-01T07:50:55.406Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46602698689/job/142487753803
    at: 2026-12-01T08:08:22.304Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/999
    at: 2026-12-01T15:21:27.320Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46618209107
    at: 2026-12-01T15:21:27.321Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
hold: null
hold_until: null
created_at: 2026-12-01T06:47:11.714Z
updated_at: 2026-12-01T15:21:27.768Z
started_at: 2026-12-01T06:47:55.258Z
closed_at: 2026-12-01T15:21:27.767Z
close_reason: "Upstream PR #999 superseded the local test patch. It repaired the slow-store and local-peer cases by allowing independent peer ordering while still checking progress, exact work, and the network boundary. Main CI 46618209107 completed green at aa2069e829a0e77426c0e69ed72c61276ed8a8dc."
resolution: null
duplicate_of: null
---
After prefetch stack #993/#994/#996 landed at 27725857e, main CI 46590343116 failed the free-threaded slow-store-list test. Astra found a known test ordering race: starting request 6 releases held request 1, but 5 can still be in independent worker preflight, so the test may see valid completion order 6,1,5 despite correct rolling progress. The assertion requires request 1 to finish last without establishing that ordering. Make the fixture test its actual fairness contract with event-based synchronization, retaining a failure if the lane blocks on the slow request. Leave production scheduling unchanged.

## Notes

Known rolling-window test flake confirmed at main 27725857e. Astra showed that list 6 may start and release 1 while 5 still runs an independent preflight. CPython 3.14.7 with the GIL disabled reproduced the exact CI failure deterministically by delaying only list 5 preflight until 1 completed: ended[-1] was 5, 1 failed in 7.63s. The existing fixture imposed an ordering its release event did not establish. Track the permanent event-based test correction separately, retaining a regression assertion for a batched or blocked lane. Run at most one replay of the failed main jobs under the documented known-flake procedure.

The same original last-completion assertion recurred on Python 3.13.14 (PR #998 hosted unit job 142482324228), ending with request 4 instead of 1. The corrected test and all 39 prefetch unit cases pass on free-threaded CPython, and a deliberately batched lane still fails the corrected test. The test-only repair is committed at 3d33da0b94f6d48b3f33a9b5785810de68baa145 and running normal verification.

Latest main at 5c6a004c exposed another ordering assumption in the same concurrent prefetch test family. Both local lists completed before the correctly deferred network request, but outcomes were recorded as 2 then 1. A controlled reversal reproduces this in the original test and its adjacent fallback test. The follow-up audit covers starts and completions for independent local peers while still pinning the governor and network boundaries and exact multiplicity. Recorded this as a known test flake and allowed one retry of the failed main job only.
