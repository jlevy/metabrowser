---
type: is
id: is-01mb1x7mjhkwcpt9w6w0gf4t3g
title: Balance inline monospace font-weight inside bold sans/serif prose and headings
kind: task
status: closed
priority: 2
version: 3
delegate: antigravity-dd271e75@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-29T22:02:48.784Z
updated_at: 2026-12-30T00:09:42.944Z
started_at: 2026-12-29T22:11:58.591Z
closed_at: 2026-12-30T00:09:42.944Z
close_reason: "Merged stack #1285 (PRs #1283, #1284, #1286, #1287, #1294) into main at c3c8660 with Public as default fontset"
resolution: null
duplicate_of: null
---
Inline `<code>` inside boldface prose (`<strong>`, `<b>`) and headings (`<h1>`–`<h6>`) inherits KPress bold weights (e.g. `--kpress-font-weight-sans-bold: 650` in `document.css`), which snaps fixed-weight mono faces (Menlo 400/700, SF Mono snapping 650->700) to heavy 700 Bold. Because monolinear mono 700 strokes have higher ink density than both high-contrast serif bold (PT Serif 700) and variable sans semibold (Source Sans 3 at 650), inline code such as `**Comparing Python `flock`-free locks too?**` looks over-bolded in serif mode and even more mismatched in sans mode. Introduce a tunable optical bold weight for inline monospace inside bold/heading contexts (coupled with Fontset/v1 variable-weight or 500/600 mono faces, since Menlo lacks 500/600) and verify optical balance across both serif and sans prose modes.
