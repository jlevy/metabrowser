---
type: is
id: is-01maz4czth8rhm92dkcf3frfv6
title: "Decision (tentative): Monospace font face and optical scale consistency (Q1-Q5)"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-28-monospace-font-scale-consistency.md
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-28T20:10:20.874Z
updated_at: 2026-12-28T20:10:20.874Z
---
For maintainer review; mb-43p3 proceeds on these tentative answers until confirmed. See Open Questions in docs/project/specs/active/plan-2026-12-28-monospace-font-scale-consistency.md:
- Q1 (.github-commit-body-pre on /pull/<n>/commits and /pull/<n>/commits/<sha>): Tentative = style in sans prose matching /commit/<sha> .git-commit-body-plain (vs 0.92x scaled monospace).
- Q2 (Prose block vs chrome block scale factors): Tentative = --inline-code-scale 0.92, --code-block-scale 0.86 (on 15px prose), --mono-block-scale 0.92 (on 14px chrome) so commit-body code blocks and diffs below them match within 0.02px (vs one shared block factor 0.88x/0.90x).
- Q3 (Eager preload for Clean mono woff2): Tentative = no eager preload on index(), matching PT Serif (vs eager preload).
- Q4 (Chrome inline <code> styling in notices / Event Log details): Tentative = unboxed mono (vs tinted 1px pill).
- Q5 (Embedded Clean monospace font face): Tentative = keep --app-mono decoupled during mb-43p3 while comparing Source Code Pro, Google Sans Code, Commit Mono, IBM Plex Mono, Geist Mono, and Planetaire in the Design System Playground (mb-hnnf).
