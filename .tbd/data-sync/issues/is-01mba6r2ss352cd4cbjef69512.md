---
type: is
id: is-01mba6r2ss352cd4cbjef69512
title: Auto-close [Nightly] CI failure issue when Nightly recovers
kind: bug
status: in_progress
priority: 2
version: 3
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
created_at: 2027-01-02T03:23:00.279Z
updated_at: 2027-01-02T04:22:35.129Z
started_at: 2027-01-02T03:23:04.044Z
---
Update .github/workflows/nightly.yml alert job and devtools/nightly_alert.py to run on all non-cancelled Nightly runs and comment/close any open [Nightly] CI failure issue upon green recovery. Update SUPPLY-CHAIN-SECURITY.md, docs/dev-e2e-testing.md, devtools/check_ci.py, and unit tests.
