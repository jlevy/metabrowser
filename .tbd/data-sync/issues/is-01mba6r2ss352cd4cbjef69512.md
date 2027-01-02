---
type: is
id: is-01mba6r2ss352cd4cbjef69512
title: Auto-close [Nightly] CI failure issue when Nightly recovers
kind: bug
status: closed
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1457
    at: 2027-01-02T04:22:35.126Z
delegate: antigravity-5ce5debb@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:23:00.279Z
updated_at: 2027-01-02T05:16:54.667Z
started_at: 2027-01-02T03:23:04.044Z
closed_at: 2027-01-02T05:16:54.667Z
close_reason: "Merged PR #1457 (merge commit dd4ef659807c9069d338730ebb2342262e0e90a1, PR CI run 53247630918 passed 22/22 checks). Updated nightly.yml alert job to if: !cancelled(), devtools/nightly_alert.py to comment and close open [Nightly] CI failure issues on green recovery, devtools/check_ci.py invariants, docs, and unit tests. Also closed stale GitHub issue #1187."
resolution: null
duplicate_of: null
---
Update .github/workflows/nightly.yml alert job and devtools/nightly_alert.py to run on all non-cancelled Nightly runs and comment/close any open [Nightly] CI failure issue upon green recovery. Update SUPPLY-CHAIN-SECURITY.md, docs/dev-e2e-testing.md, devtools/check_ci.py, and unit tests.
