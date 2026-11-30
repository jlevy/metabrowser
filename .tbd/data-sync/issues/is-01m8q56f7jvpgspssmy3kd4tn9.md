---
type: is
id: is-01m8q56f7jvpgspssmy3kd4tn9
title: Align rendered inline code with the surrounding text x-height
kind: bug
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/991
    at: 2026-11-30T21:41:53.473Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-30T21:18:56.737Z
updated_at: 2026-11-30T21:47:47.187Z
started_at: 2026-11-30T21:20:16.705Z
closed_at: 2026-11-30T21:47:47.186Z
close_reason: "Implemented in PR #991 at 9532cc8f5. Native WebKit matched the surrounding glyph height in the PR description and standalone Markdown under Clean and System. 97 focused tests and hosted CI 46519394293 passed."
resolution: null
duplicate_of: null
---
WebKit on fsqlite PR #9 measures 7.95 px x-height for inline monospace and 7.31 px for adjacent Source Sans 3, although both compute to 15 px. Use the surrounding font metrics in the shared Markdown rule, retaining the block code size, and assert optical alignment in browser checks.

## Notes

Follow-up to mb-f4y1 and PR #973. The prior rule matched computed sizes. WebKit also measured exact x-height alignment with the shared parent-relative CSS candidate under Clean and System.
