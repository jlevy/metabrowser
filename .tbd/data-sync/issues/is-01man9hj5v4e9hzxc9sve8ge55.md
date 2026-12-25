---
type: is
id: is-01man9hj5v4e9hzxc9sve8ge55
title: Replace U+2009 pseudo-element in .link-destination-icon with CSS padding (--link-icon-gap)
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
hold: null
hold_until: null
created_at: 2026-12-25T00:27:49.306Z
updated_at: 2026-12-25T00:27:56.259Z
started_at: 2026-12-25T00:27:56.258Z
---
PT Serif, Georgia, and Times lack a glyph for U+2009 (thin space), so .link-icon-leading::after { content: "\2009"; } can render a .notdef blank square between inline link icons and link text. Replace generated U+2009 content with CSS inline padding (--link-icon-gap: 0.2em) on .link-destination-icon.
