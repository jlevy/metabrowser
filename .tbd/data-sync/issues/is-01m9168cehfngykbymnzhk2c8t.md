---
type: is
id: is-01m9168cehfngykbymnzhk2c8t
title: Render supported Markdown objects inside PR and stack diff views
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1092
    at: 2026-12-04T20:00:42.500Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1093
    at: 2026-12-04T20:00:42.501Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m9168cxw7p1e38vt6qjwfvz0
parent_id: is-01m8xcc180grb24bb1vx2ft9q3
child_order_hints:
  - is-01m91ayy24g0t6hjsmdaft3ch1
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:49:52.336Z
updated_at: 2026-12-04T20:31:46.239Z
started_at: 2026-12-04T19:40:11.464Z
closed_at: 2026-12-04T20:31:46.239Z
close_reason: "Merged #1092 and #1093 as a5e4d53 with both main and candidate CI green, including macOS app contract validation, and independent senior and security review. The development preview serves the same runtime. Complete-document Full, math, and commit parity remain tracked in their own phase."
resolution: null
duplicate_of: null
---
Render Mermaid and embedded images wherever supported in Rendered Diff, Excerpt and Full while retaining Source. Bind assets to the exact before or after blob and document path, including renames. Reuse isolated rendering/trust policy, preserve fallback and cleanup.
