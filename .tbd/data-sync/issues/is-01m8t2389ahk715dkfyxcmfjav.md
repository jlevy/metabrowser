---
type: is
id: is-01m8t2389ahk715dkfyxcmfjav
title: "PR #1003 B9: step 0.3's scope and measurement are underspecified"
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
created_at: 2026-12-02T00:22:28.906Z
updated_at: 2026-12-02T00:58:24.337Z
started_at: 2026-12-02T00:22:33.060Z
closed_at: 2026-12-02T00:58:24.337Z
close_reason: "B9: fixed in 1f573a6a8: step 0.3 lists what it takes from d4b11b248 including filter-rule ownership, the three fields nothing sets or reads, and a paired measurement on build_corpus counting the Symlinks group. Dispositions: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B9, severity Low. plan :386-395, :631; contract.py:103-110. Fix: list what 0.3 takes from d4b11b248 (filter-rule ownership included); list the contract fields to delete; measure both shapes paired on a named build_corpus size, counting 0.4's Symlinks group.
