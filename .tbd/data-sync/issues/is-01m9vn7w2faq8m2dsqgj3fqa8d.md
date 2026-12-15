---
type: is
id: is-01m9vn7w2faq8m2dsqgj3fqa8d
title: Fix Rendered | Source toggle collapsing diff file cards on real clicks
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-18f4fe95@macbookpro
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-15T01:31:59.435Z
updated_at: 2026-12-15T11:49:02.145Z
started_at: 2026-12-15T01:33:23.793Z
closed_at: 2026-12-15T11:49:02.145Z
close_reason: "Fixed in PR #1119 at 07df6742d; Review A addressed (A1-A4 fixed) and CI 20/20 green"
resolution: null
duplicate_of: null
---
Clicking the Rendered | Source chooser in a diff file bar collapses/expands the file card instead of just switching view. Root cause: filterControls.bind(control) runs before bar's bubble-phase click listener; on real browser clicks a microtask checkpoint runs between listeners, drawControl replaces control.innerHTML detaching event.target, so event.target.closest('.diff-markdown-control') returns null and fileDisclosure toggles expansion. Fix fileDisclosure to inspect event.composedPath() up to bar (with fallback to closest), and cover with browserless + real-click Chrome tests.
