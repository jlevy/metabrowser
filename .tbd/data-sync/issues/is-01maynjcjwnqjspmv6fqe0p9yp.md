---
type: is
id: is-01maynjcjwnqjspmv6fqe0p9yp
title: Accent both interior dividers flanking the active segment in joined single-choice chip groups
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-28T15:51:09.148Z
updated_at: 2026-12-28T16:09:25.815Z
started_at: 2026-12-28T15:51:36.899Z
closed_at: 2026-12-28T16:09:25.815Z
close_reason: 'Landed in cosmetic_code_fixes (7ace79f8b): accented both interior dividers flanking the checked segment in joined .chip-group[data-select="one"] while keeping wrapped chip clusters independently bordered; verified with make lint-check and Chrome computed-style tests.'
resolution: null
duplicate_of: null
---
Commit 1eff65d2 (mb-0qum) added border-color: var(--link) to .chip-group[data-select="one"] > .chip[aria-checked="true"]. In joined segmented controls (.chip-group[data-layout="joined"]), interior dividers are drawn by .chip + .chip { border-left: 1px solid var(--viz-border-subtle) }, so only the active item's left divider turns --link (leaving the first item with zero accented dividers and middle items asymmetrically accented on the left only). Color both interior dividers flanking the active segment in joined single-select chip groups (one divider at the left or right edge), without affecting wrapped chip clusters (data-layout="wrap" / data-fit="wrap").
