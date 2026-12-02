---
type: is
id: is-01m8sy2v24aj8d30ax2wpygd4j
title: Check optical baseline alignment of inline code in Markdown
kind: bug
status: in_progress
priority: 2
version: 4
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-12-01T23:12:21.046Z
updated_at: 2026-12-01T23:21:06.331Z
started_at: 2026-12-01T23:19:36.581Z
---
Inline code looks vertically offset alongside serif and sans prose. Measure the glyph baseline separately from the border and padding of the inline-code box with the standard font sets, and adjust the shared treatment if the measurements support it.

## Notes

The final installed 0.92 preview recorded zero glyph baseline offset in 24 WebKit and Chromium heading, paragraph, and table cases. The shared padding reduced mean absolute distance from the neighboring capitals’ center from 0.72 to 0.26 CSS px. Astra reviewed specificity and retained glyph room. Both Chrome typography tests passed, the native WebKit Docs sample read 0.920, and the final Docs preview was reopened in the default browser.
