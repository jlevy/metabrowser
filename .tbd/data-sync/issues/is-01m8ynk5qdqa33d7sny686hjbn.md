---
type: is
id: is-01m8ynk5qdqa33d7sny686hjbn
title: Keep Treemap file icons legible on filtered hover fills
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-03T19:20:11.244Z
updated_at: 2026-12-03T19:20:11.244Z
---
The existing Treemap hover treatment filters the marked cell background on .tm-marks while file glyphs remain on the separate unfiltered .tm-icons canvas. Headless Chrome on macOS, 2026-12-03, with the shared 72% icon-ink candidate for PR #1053: TypeScript clears 3.0696:1 on its normal family-tinted cell, but the light-theme brightness(0.7) saturate(1.35) mark drops that to 1.4810:1. The dark-theme minimum is Markdown, 4.4422:1 normally and 3.1567:1 under brightness(1.3) saturate(1.25). tests/dom/overview-legend-hover-chrome.mjs records filteredTreemapHover for every registry family in both themes. Preserve graphical-mark contrast on hovered cells and legend-marked families, including dense icon-only cells. Choose a shared hover-ink or background treatment deliberately; changing hover semantics is separated from the normal-surface palette correction in PR #1053. Relevant code: builtin_plugins/folder/styles.css .tm-marks and builtin_plugins/folder/treemap-map.js paintIcons/drawCellHover.
