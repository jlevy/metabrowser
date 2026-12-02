---
type: is
id: is-01m8t235arj1wgky341s42kwrb
title: "PR #1003 B2: step 0.6 waits on Open Question 1, and the serial bead chain makes 0.7, 0.8, and Phase 1 wait"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t22mq9gdcqky1tgmmcz068
hold: null
hold_until: null
created_at: 2026-12-02T00:22:25.880Z
updated_at: 2026-12-02T00:58:22.364Z
started_at: 2026-12-02T00:22:33.042Z
closed_at: 2026-12-02T00:58:22.363Z
close_reason: "B2: fixed in 1f573a6a8 per maintainer decision 4 (Q7 follows fdu; Open Question 1 closed); Phase 0 states real dependencies and the beads are rewired: 0.2 blocks 0.3 and 0.6, 0.3 -> 0.4 -> 0.5, 0.1/0.7/0.8 independent. Dispositions: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B2, severity Medium. plan :422-430, :644-646; beads mb-bxty, mb-iyu7, mb-gkaf, mb-n6ih. Fix per maintainer decision of 2026-12-02: Q7 follows fdu (Open Question 1 closed); rewire Phase 0's beads to real dependencies: 0.2 before 0.3 and 0.6, 0.3 -> 0.4 -> 0.5; 0.1, 0.7, 0.8 independent.
