---
type: is
id: is-01mb6k9x5m2gwbn7cd7bbwd416
title: Fix Public WebKit monospace 1ex inflation, unbox heading/table inline code, and add systematic Markdown table wrapping
kind: task
status: closed
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1384
    at: 2026-12-31T17:57:26.369Z
delegate: antigravity-52589921@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-31T17:45:29.508Z
updated_at: 2026-12-31T18:11:57.959Z
started_at: 2026-12-31T17:45:42.593Z
closed_at: 2026-12-31T18:11:57.959Z
close_reason: "Merged in PR #1384 (fix Public WebKit 1ex override inflation, unbox heading/table inline code with --inline-code-unboxed-lift, add 5-part Markdown table wrapping and <wbr> technical-delimiter breaks, and update design system + measurements)."
resolution: null
duplicate_of: null
---
Fix WebKit 1ex inflation on prepended unicode-range overrides via primary-first range subtraction (css.py & Playground tuner.js); restore Step 2 0.935x boxed inline-code calibration on Public/Hanken; unbox inline code in headings and tables with --inline-code-unboxed-lift (0.970x geometric mean); implement 5-part systematic Markdown table wrapping (whole-word min-content, no header hyphenation, zero cell floor, numeric nowrap, server-side <wbr> technical-delimiter breaks); update docs/design-system.md and explorations/performance-loop/design-rule-measurements.md.
