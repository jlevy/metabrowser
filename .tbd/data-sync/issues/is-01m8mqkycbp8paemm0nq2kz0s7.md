---
type: is
id: is-01m8mqkycbp8paemm0nq2kz0s7
title: Correct quoted YAML mapping keys in rendered Markdown fences
kind: bug
status: open
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
created_at: 2026-11-29T22:43:09.320Z
updated_at: 2026-11-30T07:30:06.967Z
started_at: 2026-11-30T07:29:42.108Z
---
The KPress 0.3.11 Pygments YAML lexer emits string tokens for quoted mapping keys, confirmed through the live Document route in Chrome. The same source uses mapping key tokens in Metabrowser Source, Markdown front matter, structured fence Source, and diffs. Pygments uses the same punctuation token class for mapping colons and flow separators, so the style layer cannot safely distinguish quoted keys from values. Correct the upstream lexer and adopt the correction through the locked KPress path.

## Notes

Independent Astra confirmed the same quoted-key highlighting on v0.14.0 and current main under KPress 0.3.11 and Pygments 2.20.0. Their YAML lexer uses identical string tokens for quoted keys and values in rendered Markdown fences. Plain keys now use normal ink. Keep open for the upstream key-role token and the locked dependency update.
