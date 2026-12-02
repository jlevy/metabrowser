---
type: is
id: is-01m8t62j71fgwsv5ekzrxqxf2j
title: "PR #1003 C4: 0.6 forks the 0.2-0.5 stack, 0.7 does not follow 0.2, and a fragment at :408"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t622zmmt3m5anpvpzsys6p
hold: null
hold_until: null
review: null
created_at: 2026-12-02T01:32:00.609Z
updated_at: 2026-12-02T01:45:40.922Z
started_at: 2026-12-02T01:33:51.254Z
closed_at: 2026-12-02T01:45:40.922Z
close_reason: "Fixed in bffaee50c: 0.6 and 0.7 are based on main and land after 0.2 merges; dependency mb-1q35 -> mb-iyu7 added; 0.7 listed after 0.2; the mb-n6ih fragment fixed."
resolution: null
duplicate_of: null
---
Low. plan:401-408; beads mb-bxty, mb-iyu7. Fix: 0.6 either based on main landing after 0.2 merges, or on top of the chain (pick one); add the dependency mb-1q35 -> mb-iyu7 and add 0.7 to plan:402; fix the sentence fragment at :408. Review C on #1003: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331588812
