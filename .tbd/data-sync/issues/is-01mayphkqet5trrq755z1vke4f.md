---
type: is
id: is-01mayphkqet5trrq755z1vke4f
title: Systematically slim down scrollbars across nav column, panes, and text/code inserts
kind: task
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
created_at: 2026-12-28T16:08:12.269Z
updated_at: 2026-12-28T18:21:25.658Z
started_at: 2026-12-28T16:08:34.952Z
closed_at: 2026-12-28T18:21:25.658Z
close_reason: "Landed in cosmetic_code_fixes (f262d2eb8): systematically slimmed all scrollbars to 7px track / 3px inset pill thumb via transparent track + content-box clip, gated global scrollbar-width/scrollbar-color inside @supports not selector(::-webkit-scrollbar), reset KPress scrollbar-width overrides, updated design-system.md, and added Chrome tests across 25 surfaces."
resolution: null
duplicate_of: null
---
Make all scrollbars systematically thinner across the nav column, preview panes, menus, and text/code inserts. Investigate and fix the Chrome 121+ standard-property override where global scrollbar-width: thin + scrollbar-color disables ::-webkit-scrollbar (causing 11px native classic scrollbars instead of custom slim styled scrollbars), tune --scrollbar-width and thumb tokens for a sleek thin thumb with comfortable hit area in both light and dark themes, ensure KPress/plugin text inserts inherit matching surface tracks, update any tests/docs pinning the old 11px gutter, and add Chrome verification that the rendered scrollbar gutter actually matches the slim token.
