---
type: is
id: is-01m8sxjeqj0s2df9dm4rgy65me
title: "PR #1003 A5: Phase 0 waits on an fdu event it does not depend on"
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
created_at: 2026-12-01T23:03:24.146Z
updated_at: 2026-12-01T23:15:18.519Z
started_at: 2026-12-01T23:03:35.619Z
closed_at: 2026-12-01T23:15:18.519Z
close_reason: "A5: fixed in `b506e5f46`: Phase 0 starts now; steps 0.1 to 0.7 need nothing from fdu, and only 0.8, vendoring, waits for stack #228 (which has since grown to #242, the public-types step), as the brief and this finding asked."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A5, severity Medium. plan:9, :306-307. Fix: steps needing nothing from fdu start now; only vendoring waits for stack #228.
