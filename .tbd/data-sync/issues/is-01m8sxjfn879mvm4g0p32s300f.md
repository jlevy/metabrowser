---
type: is
id: is-01m8sxjfn879mvm4g0p32s300f
title: "PR #1003 A7: A failed fdu root has no answer on the wire"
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
created_at: 2026-12-01T23:03:25.095Z
updated_at: 2026-12-01T23:15:19.109Z
started_at: 2026-12-01T23:03:35.623Z
closed_at: 2026-12-01T23:15:19.109Z
close_reason: "A7: fixed in `b506e5f46`: the typed-503 fix (`claude/mb-groundwork-5-typed-503`, `614d4eff2`) is now Phase 0 step 0.1 (`mb-afth`), adopting only its two outcomes (no #976 vocabulary, no re-probe hint, no retry machine). A new **A Failed Root** section states the answer: the provider catches `OpenedIndexError` and reports phase `failed`, and every route answers 503 `inventory_unavailable` with no retry hint. The stream resynchronizes, and `metab --walk` stops naming the code. It also notes that G26 is on fdu's can-follow list but sits below #235 in stack #228."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A7, severity Medium. plan:223-224, :76-78, :440-443, :463-466; server.py:6303-6309; contract.py:1722-1747. Fix: the typed-503 fix (claude/mb-groundwork-5-typed-503) as a Phase 0 step; state what a failed root answers.
