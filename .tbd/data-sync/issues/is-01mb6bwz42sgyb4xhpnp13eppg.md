---
type: is
id: is-01mb6bwz42sgyb4xhpnp13eppg
title: Audit and fix Complexity Contours glyph shapes and file role visibility
kind: bug
status: in_progress
priority: 2
version: 3
delegate: antigravity-c7a72ff5@spud10
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2026-12-31T15:36:05.505Z
updated_at: 2026-12-31T16:43:54.692Z
started_at: 2026-12-31T16:43:54.691Z
---
In Complexity Contours on real repos, nodes appear almost exclusively as circles despite test files, wrappers, monoliths, and docs. Audit role classification, graph truncation/inclusion, glyph size/contrast, and legend honesty.

## Notes

Root causes verified by Contours Glyph & Role Analyst on live /graph: 256/256 (100%) default plotted nodes were circles because: (1) default roleScope='authored' filtered out all 173 tests (square) while vizz's authored view differentiated exported/unexported/plugin; (2) 71 vendor Mermaid generated-harness chunks (54 falsely marked is_wrapper via 1-line .mjs <=50 lines!) burned 14% of top-500 slots, evicting real authored wrappers AND 6 of 13 Spatial Review Notes (app.js, plugin-sdk-views.js, git-panel.js, health-status.js, color_oklch.py, keymap.py); (3) /graph only walks GRAPH_EXTENSIONS so doc (page) and config-ci (triangle) are structurally 0 while LEGEND_GLYPHS statically showed all 5; (4) 68 monoliths and 133 cyclic files had no resting glyph/ring geometry. Fix: exclude generated-harness/fixture from stealing top-500 slots and pin annotation + cycle targets before degree ranking; guard is_wrapper_file against minified vendor chunks and large .d.ts files; default roleScope to 'all' (showing Source + Test + Wrapper + Monolith + Cycle ring) and dynamically show only glyph shapes actually present in the current dataset.
