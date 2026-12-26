---
type: is
id: is-01masgctjzjqmw4sbt1dhncmb5
title: Add static design-vocabulary gates and Chrome layout tests for companion rails and vertical rhythm invariants
kind: task
status: closed
priority: 2
version: 3
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
parent_id: is-01masgbp4yf2j68jz5h70k307q
hold: null
hold_until: null
review: null
created_at: 2026-12-26T15:44:31.838Z
updated_at: 2026-12-26T18:31:45.532Z
started_at: 2026-12-26T16:21:50.683Z
closed_at: 2026-12-26T18:31:45.532Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Add structural checks in tests/test_design_vocabulary.py (forbidding bespoke rail heading classes, inter-section rail dividers, unnamed 68rem rail container queries, and unanchored .content-body display: grid containers) and live headless Chrome tests covering: (1) pixel-aligned 15rem companion rails at >= 70rem across Markdown TOC, Overview File Legend, Overview About rail, PR Conversation, and Issue pages including nav-collapsed --reading-unit centering; (2) narrow < 70rem top placement, calm borderless styling, and wrapping layout; (3) content-independent vertical spacing on 1440x1200 short vs. long PR/Issue pages; and (4) heading proximity and compact vertical spacing around tables, blockquotes, and diagrams in PR/Issue prose comments.
