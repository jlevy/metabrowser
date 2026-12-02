---
type: is
id: is-01m8t23714n4eyqmwr90a96npa
title: "PR #1003 B6: the gate should say how G26 (#234) arrives"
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
created_at: 2026-12-02T00:22:27.620Z
updated_at: 2026-12-02T00:22:33.053Z
started_at: 2026-12-02T00:22:33.053Z
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B6, severity Low. plan :238-247, :265, :455-468. Fix: #242 brings every layer below, #234 among them, by fdu's merge-through-#242 rule; 1.1 checks fdu.opened.OpenedIndexPanicError in the pinned release.
