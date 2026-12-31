---
type: is
id: is-01mb70jbm5ftsr9e7pvcp1mceh
title: Align embedded KPress TOC selection and hover accent with host nav column
kind: task
status: in_progress
priority: 2
version: 2
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-31T21:37:17.956Z
updated_at: 2026-12-31T21:37:52.154Z
started_at: 2026-12-31T21:37:52.153Z
---
Bridge KPress public tokens --kpress-doc-accent, --kpress-doc-surface-hover, and --kpress-doc-surface-selected to --link, --hover-bg, and --highlight-bg inside @media screen so embedded TOC active/hover highlights, focus rings, and interactive document controls match the host navigation column instead of KPress's default teal accent.
