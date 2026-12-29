---
type: is
id: is-01mb13fqz1tbf19x9qgb6xmpee
title: "GitHub labels on PR/Issue pages: unify sizing and styling with standard status badges (20px) while keeping colored background"
kind: task
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1289
    at: 2026-12-29T16:29:21.049Z
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mb1bgw7evpa2783p0qdkthxp
hold: null
hold_until: null
review: null
created_at: 2026-12-29T14:32:51.424Z
updated_at: 2026-12-29T18:05:48.390Z
started_at: 2026-12-29T14:35:51.888Z
closed_at: 2026-12-29T18:05:48.390Z
close_reason: "Merged in formal GitHub PR stack #1293 (#1288-#1292) to main at 2ff2e97."
resolution: null
duplicate_of: null
---
User reported GitHub labels (.github-pull-label) on PR/Issue detail pages render very small (16px compact chip height vs 20px .file-header-badge / [Open] / [Ready to merge]). Audit all usages of .github-pull-label (PR/Issue detail headers, companion metadata rail, overview lists, compact rows) and unify detail-page/standard labels with .file-header-badge / .github-pull-badge geometry (20px height, font-size, padding, radius, optical centering) while preserving GitHub's colored background/border/ink treatment, plus compact modifier where truly density-constrained if applicable.
