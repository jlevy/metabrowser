---
type: is
id: is-01m8n23mzbc44jwxkbe0897ew0
title: Size inline code with its surrounding rendered text
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/973
    at: 2026-11-30T01:55:40.133Z
delegate: codex@spud10.local
labels:
  - design-system
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-30T01:46:29.738Z
updated_at: 2026-11-30T01:55:40.135Z
started_at: 2026-11-30T01:46:53.870Z
---
Use the containing text’s computed size for inline code in Markdown headings, prose, tables, and rendered comparisons. Keep the shared monospace face and the existing block-code and compact UI typography roles. Document the distinction and enforce it with browser paint checks.

## Notes

Exact-head PR #973 applies an inline sizing rule and preserves block typography. The neutral fixture reproduced 12.3 px inline code against a 25.5 px Markdown H1 before the fix. Chromium passed the expanded typography contract and offscreen WebKit confirmed matching heading, nested link, prose and table sizes. Full verification and independent review are tracked on the PR.
