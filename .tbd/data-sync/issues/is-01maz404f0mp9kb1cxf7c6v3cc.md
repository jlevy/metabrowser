---
type: is
id: is-01maz404f0mp9kb1cxf7c6v3cc
title: "Implement mb-2t4w optical scaling: fix oversized commit/chrome monospace blocks and unify inline/block x-height scale tokens"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-28-monospace-font-scale-consistency.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-28T20:03:19.624Z
updated_at: 2026-12-28T21:10:04.194Z
started_at: 2026-12-28T20:04:40.670Z
closed_at: 2026-12-28T21:10:04.194Z
close_reason: Unified face-independent optical monospace scaling and fixed oversized commit/KPress/chrome/Event Log blocks; landed on stack/cosmetic-5-monospace-scale (0fc5f3c44)
resolution: null
duplicate_of: null
---
Implement the face-independent optical monospace scaling and oversized-block fixes from plan-2026-12-28-monospace-font-scale-consistency.md (leaving the Clean monospace font face choice decoupled until selected in the Design Playground): style .github-commit-body-pre as sans prose matching /commit/<sha>, fix 4-space indented KPress <pre><code>, fallback .md-body pre, .kpress-tooltip code/pre, chrome inline <code>, and Event Log values, wire unified font-size-adjust optical roles (--inline-code-scale 0.92, --code-block-scale 0.86, --mono-block-scale 0.92), update design-system.md, and add static + Chrome x-height ratio tests.
