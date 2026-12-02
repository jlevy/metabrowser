---
type: is
id: is-01m8sxjpdkvfpbh52a89vhw3w1
title: "PR #1003 A21: On Open Question 4, reusing UnsupportedSourceCapabilityError confuses provider gaps with subject gaps"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:32.019Z
updated_at: 2026-12-01T23:15:23.785Z
started_at: 2026-12-01T23:03:35.652Z
closed_at: 2026-12-01T23:15:23.785Z
close_reason: "A21: fixed in `b506e5f46`: Open Question 2 (formerly 4) carries the consequences: the error's subject-gap meaning, its reader sentence, and `/api/capabilities` still advertising the feature. It also states that reuse needs provider-gap capability names distinguishable from subject gaps, and a capabilities report of the gap."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A21, severity Suggestion. source.py:92-97.
