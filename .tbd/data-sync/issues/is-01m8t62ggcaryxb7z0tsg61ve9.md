---
type: is
id: is-01m8t62ggcaryxb7z0tsg61ve9
title: "PR #1003 C2: 0.3's GroupedTreeQuery measurement counts the Symlinks group only 0.4 creates"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t622zmmt3m5anpvpzsys6p
hold: null
hold_until: null
created_at: 2026-12-02T01:31:58.859Z
updated_at: 2026-12-02T01:33:50.828Z
started_at: 2026-12-02T01:33:50.828Z
---
Medium. Plan step 0.3 (plan:449-458), bead mb-r6b0; TreeGroupFilter refuses anything but a type group or age band (contract.py). Fix (option b, chosen in the brief): move the keep-or-delete decision on GroupedTreeQuery to the start of 0.5, after 0.4 lands; update mb-r6b0 and mb-ta8h. Review C on #1003: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331588812
