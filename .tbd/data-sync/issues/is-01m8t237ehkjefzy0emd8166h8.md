---
type: is
id: is-01m8t237ehkjefzy0emd8166h8
title: "PR #1003 B7: A Failed Root reports a phase nothing can read"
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
created_at: 2026-12-02T00:22:28.049Z
updated_at: 2026-12-02T00:58:23.752Z
started_at: 2026-12-02T00:22:33.056Z
closed_at: 2026-12-02T00:58:23.751Z
close_reason: "B7: fixed in 1f573a6a8 (drop phase failed): every read and changes() raise, every route including /api/index/meta and /_debug/inventory answers 503 inventory_unavailable; step 1.2 resyncs attached connections when changes() raises. Dispositions: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B7, severity Low. plan :240-243; contract.py:1749-1760 (the handle has no state()). After a panic every fdu call raises, state() included. Fix: say what a failed fdu root answers, consistent with step 0.1's typed 503, and drop phase failed.
