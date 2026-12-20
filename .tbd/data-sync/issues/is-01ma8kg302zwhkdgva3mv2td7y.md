---
type: is
id: is-01ma8kg302zwhkdgva3mv2td7y
title: "Flake: test_checkout_revisions._live_tree returns mid-walk tree before indexing completes on 3.14t"
kind: bug
status: open
priority: 2
version: 1
labels:
  - flake
dependencies: []
created_at: 2026-12-20T02:11:39.137Z
updated_at: 2026-12-20T02:11:39.137Z
---
Observed on main push CI run 50565383749 (job 156025144406, unit 3.14t 1/2): tests/test_checkout_revisions.py:387 failed with ['NOTES.md', 'README.md', 'STAGED.md'] missing 'UNTRACKED.md'. _live_tree() loops only while _tree(client) is empty rather than waiting for /api/tree indexing==False, so on free-threaded 3.14t it can observe a partial in-progress walk.
