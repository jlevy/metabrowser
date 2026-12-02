---
type: is
id: is-01m8t62hetas0837zc4zmz1eak
title: "PR #1003 C3: 'every change of lifecycle phase is a change batch' contradicts A Failed Root and close()"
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
created_at: 2026-12-02T01:31:59.834Z
updated_at: 2026-12-02T01:45:40.336Z
started_at: 2026-12-02T01:33:51.093Z
closed_at: 2026-12-02T01:45:40.336Z
close_reason: "Fixed in bffaee50c: the rule covers a phase change the provider can still read; a handle that cannot read its state raises from changes(), and close() ends the stream; tests named (conformance: settled complete and budget-stopped; Python: discovery failure)."
resolution: null
duplicate_of: null
---
Low. plan:200-201, :568-571 vs A Failed Root (:247-252); contract.py phases. Fix: scope the rule to a phase change the provider can still read; a handle that cannot read its state raises from changes(), and close() ends the stream. Test discovery settling and a discovery failure under Python. Review C on #1003: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331588812
