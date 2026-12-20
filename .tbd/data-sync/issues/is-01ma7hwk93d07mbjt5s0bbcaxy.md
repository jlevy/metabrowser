---
type: is
id: is-01ma7hwk93d07mbjt5s0bbcaxy
title: "Object Model Phase 1.2: SDK view-header frame, mb.objects store & projection handle, and mountList host"
kind: task
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-f9c9953b@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma7gv250zyv2vsrrfy1982cf
child_order_hints:
  - is-01ma87yn8yvekps0wvfezm7e90
  - is-01ma8ejsvfzef5jfyww736n1f5
hold: null
hold_until: null
review: null
created_at: 2026-12-19T16:24:17.443Z
updated_at: 2026-12-20T01:32:11.989Z
started_at: 2026-12-19T16:50:26.769Z
closed_at: 2026-12-20T01:32:11.989Z
close_reason: "Merged in PR #1131 (Stack #1133, main merge commit f590353)"
resolution: null
duplicate_of: null
---
Layer 2 of mb-ihv9 formal stack: reusable SDK view-header frame (mb-7t5s), static/object-store.js (mb.objects with projection handle, SourcePinGuard pin scoping, refresh-plan registration), static/object-list.js (mountList with windowing, compact Overview slices, both keyboard contracts, automatic in-place updates preserving scroll/focus/avatars), types.d.ts, and browserless DOM sessions.

## Notes

Layer 2 PR #1131 (branch stack/om-p1-2-store-and-list, stack #1133)
