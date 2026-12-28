---
type: is
id: is-01maynjcjwnqjspmv6fqe0p9yp
title: Accent both interior dividers flanking the active segment in joined single-choice chip groups
kind: bug
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-28T15:51:09.148Z
updated_at: 2026-12-28T15:51:36.899Z
started_at: 2026-12-28T15:51:36.899Z
---
Commit 1eff65d2 (mb-0qum) added border-color: var(--link) to .chip-group[data-select="one"] > .chip[aria-checked="true"]. In joined segmented controls (.chip-group[data-layout="joined"]), interior dividers are drawn by .chip + .chip { border-left: 1px solid var(--viz-border-subtle) }, so only the active item's left divider turns --link (leaving the first item with zero accented dividers and middle items asymmetrically accented on the left only). Color both interior dividers flanking the active segment in joined single-select chip groups (one divider at the left or right edge), without affecting wrapped chip clusters (data-layout="wrap" / data-fit="wrap").
