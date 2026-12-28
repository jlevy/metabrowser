---
type: is
id: is-01mayphkqet5trrq755z1vke4f
title: Systematically slim down scrollbars across nav column, panes, and text/code inserts
kind: task
status: in_progress
priority: 2
version: 2
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-28T16:08:12.269Z
updated_at: 2026-12-28T16:08:34.953Z
started_at: 2026-12-28T16:08:34.952Z
---
Make all scrollbars systematically thinner across the nav column, preview panes, menus, and text/code inserts. Investigate and fix the Chrome 121+ standard-property override where global scrollbar-width: thin + scrollbar-color disables ::-webkit-scrollbar (causing 11px native classic scrollbars instead of custom slim styled scrollbars), tune --scrollbar-width and thumb tokens for a sleek thin thumb with comfortable hit area in both light and dark themes, ensure KPress/plugin text inserts inherit matching surface tracks, update any tests/docs pinning the old 11px gutter, and add Chrome verification that the rendered scrollbar gutter actually matches the slim token.
