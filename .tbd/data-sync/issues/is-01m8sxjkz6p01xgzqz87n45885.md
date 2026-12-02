---
type: is
id: is-01m8sxjkz6p01xgzqz87n45885
title: "PR #1003 A16: Two doc pointers are stale or duplicated"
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
created_at: 2026-12-01T23:03:29.510Z
updated_at: 2026-12-01T23:15:22.060Z
started_at: 2026-12-01T23:03:35.641Z
closed_at: 2026-12-01T23:15:22.060Z
close_reason: "A16: fixed in `1982203a1` and `b506e5f46`: `arch-inventory-provider.md` points the shared performance gate at the rebuild plan's Phase 3. The plan's second consumer table is deleted; it links the Consumer Mapping, and each step updates the mapping."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A16, severity Low. arch-inventory-provider.md:383-385, :387-399; plan:157-168. Fix: repoint the performance-gate pointer; link the Consumer Mapping instead of a second table.
