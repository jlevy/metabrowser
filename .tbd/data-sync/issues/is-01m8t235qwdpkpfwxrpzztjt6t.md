---
type: is
id: is-01m8t235qwdpkpfwxrpzztjt6t
title: "PR #1003 B3: --stream stays on the Python walker without saying so"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t22mq9gdcqky1tgmmcz068
hold: null
hold_until: null
created_at: 2026-12-02T00:22:26.300Z
updated_at: 2026-12-02T00:22:33.045Z
started_at: 2026-12-02T00:22:33.045Z
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B3, severity Medium. plan :435-438; cli/walk_cli.py:183-191; walk.py:556-578, :563; docs/command-line.md:482; events_route.py:494-525. Fix per maintainer decision of 2026-12-02: step 0.7 routes --stream through the provider's changes() and the coordinator, replacing the walker path; correct walk.py's docstring and command-line.md; the fdu lane's --stream goldens exercise fdu; name any capability the contract lacks.
