---
type: is
id: is-01m8qhb0732mqa10r6wza6fpa0
title: Rendered documents through a keep, at the view each tab opens
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
delegate: claude-code@spud10
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
hold: null
hold_until: null
review: null
created_at: 2026-12-01T00:51:08.129Z
updated_at: 2026-12-27T15:40:34.740Z
started_at: 2026-12-01T01:14:41.373Z
closed_at: 2026-12-27T15:40:34.740Z
close_reason: "Verified shipped on origin/main in #993 (b933fd428), #994 (4341ddea6), and #996 (82f7ea07f, 1bf34f35b, bd67f2854)."
resolution: null
duplicate_of: null
---
pull-rendered-diff answers no-store and the prefetch asks Concise with prefetch=1, so Docs (prefer-full) and Changes fetch every first-screen document again on each mount. Keep them by exact ask, joined in flight, prefetched at the view each tab opens with.
