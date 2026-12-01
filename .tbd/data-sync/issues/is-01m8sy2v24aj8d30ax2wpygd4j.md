---
type: is
id: is-01m8sy2v24aj8d30ax2wpygd4j
title: Check optical baseline alignment of inline code in Markdown
kind: bug
status: in_progress
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-12-01T23:12:21.046Z
updated_at: 2026-12-01T23:19:38.669Z
started_at: 2026-12-01T23:19:36.581Z
---
Inline code looks vertically offset alongside serif and sans prose. Measure the glyph baseline separately from the border and padding of the inline-code box with the standard font sets, and adjust the shared treatment if the measurements support it.

## Notes

Baseline markers showed zero glyph offset in all 24 browser/font/role cases. Centering the background with 0.15em/0.05em block padding reduced mean absolute cap-center error from 0.81 to 0.31 CSS px in the comparison, without moving the glyphs. Astra reviewed the shared rule and confirmed it wins in KPress and fallback Markdown. Both Chrome typography tests passed.
