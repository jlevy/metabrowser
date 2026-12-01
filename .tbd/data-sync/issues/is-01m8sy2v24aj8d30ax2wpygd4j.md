---
type: is
id: is-01m8sy2v24aj8d30ax2wpygd4j
title: Check optical baseline alignment of inline code in Markdown
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
created_at: 2026-12-01T23:12:21.046Z
updated_at: 2026-12-01T23:12:21.046Z
---
Inline code looks vertically offset alongside serif and sans prose. Measure the glyph baseline separately from the border and padding of the inline-code box with the standard font sets, and adjust the shared treatment if the measurements support it.
