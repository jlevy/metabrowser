---
type: is
id: is-01mb70jbm5ftsr9e7pvcp1mceh
title: Align embedded KPress TOC selection and hover accent with host nav column
kind: task
status: closed
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1390
    at: 2026-12-31T22:24:13.985Z
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-31T21:37:17.956Z
updated_at: 2027-01-01T01:41:37.187Z
started_at: 2026-12-31T21:37:52.153Z
closed_at: 2027-01-01T01:41:37.187Z
close_reason: "Merged to main via PR #1390 (Stack #1392, bca77e9): aligned embedded KPress TOC accent and hover/selected surfaces to host nav tokens."
resolution: null
duplicate_of: null
---
Bridge KPress public tokens --kpress-doc-accent, --kpress-doc-surface-hover, and --kpress-doc-surface-selected to --link, --hover-bg, and --highlight-bg inside @media screen so embedded TOC active/hover highlights, focus rings, and interactive document controls match the host navigation column instead of KPress's default teal accent.
