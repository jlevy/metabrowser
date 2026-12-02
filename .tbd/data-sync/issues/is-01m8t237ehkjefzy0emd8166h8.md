---
type: is
id: is-01m8t237ehkjefzy0emd8166h8
title: "PR #1003 B7: A Failed Root reports a phase nothing can read"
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
created_at: 2026-12-02T00:22:28.049Z
updated_at: 2026-12-02T00:22:33.056Z
started_at: 2026-12-02T00:22:33.056Z
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B7, severity Low. plan :240-243; contract.py:1749-1760 (the handle has no state()). After a panic every fdu call raises, state() included. Fix: say what a failed fdu root answers, consistent with step 0.1's typed 503, and drop phase failed.
