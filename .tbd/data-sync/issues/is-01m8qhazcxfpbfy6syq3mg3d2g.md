---
type: is
id: is-01m8qhazcxfpbfy6syq3mg3d2g
title: Docs reads its narrowed comparison through the keep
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
created_at: 2026-12-01T00:51:07.292Z
updated_at: 2026-12-27T15:40:34.731Z
started_at: 2026-12-01T00:51:17.588Z
closed_at: 2026-12-27T15:40:34.731Z
close_reason: "Verified shipped on origin/main in #993 (b933fd428), #994 (4341ddea6), and #996 (82f7ea07f, 1bf34f35b, bd67f2854)."
resolution: null
duplicate_of: null
---
The Docs tab read its comparison (group=type:docs) on every mount, at an address nothing prefetched. Read it through the document's comparison keep, prefetched once the page knows the comparison changes a document.
