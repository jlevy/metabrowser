---
type: is
id: is-01mbbr4ywy1q5eqqg2rhpqb07y
title: Fix website docs navigation hierarchy, active sidebar orientation on /repo/ pages, lower TOC threshold, and add structure/examples to sparse docs
kind: feature
status: closed
priority: 2
version: 3
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2027-01-02T17:46:22.493Z
updated_at: 2027-01-02T18:10:01.535Z
started_at: 2027-01-02T17:46:55.081Z
closed_at: 2027-01-02T18:10:01.535Z
close_reason: "Passed 14/14 CI in 4m48s and squash-merged in PR #1487: added /repo/ root index, contextual Repository left-rail active item + breadcrumbs, lowered TOC threshold (2 headings / 150 words) with reserved rail, static non-hoverable 'On This Page' TOC heading (plus upstream issue jlevy/kpress#115), and structured Plugin Quickstart with 3 built-in plugin examples."
resolution: null
duplicate_of: null
---
Ensure every website docs and mirrored /repo/ page gives clear hierarchy and left-sidebar active orientation (e.g. /repo/docs/benchmark-scale.html), lower KPress auto-TOC threshold so every scrollable page has a right-hand TOC, and add clearer section headings and built-in examples to sparse manuals like docs/plugin-quickstart.md.
