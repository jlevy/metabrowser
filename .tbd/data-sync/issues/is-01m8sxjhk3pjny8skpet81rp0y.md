---
type: is
id: is-01m8sxjhk3pjny8skpet81rp0y
title: "PR #1003 A11: Known difference contradicts native or typed unsupported"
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
created_at: 2026-12-01T23:03:27.075Z
updated_at: 2026-12-01T23:15:20.358Z
started_at: 2026-12-01T23:03:35.632Z
closed_at: 2026-12-01T23:15:20.357Z
close_reason: "A11: fixed in `b506e5f46`: Approach now defines the only two allowed non-unsupported entries: *known*, a shape the provider cannot detect (G14), and *accepted*, kept by decision (decision 3). Phase 3 requires every unsupported and known entry gone."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A11, severity Low. plan:136-137, :254, :357. Fix: state in Approach when a different answer is allowed and that Phase 3 needs them gone.
