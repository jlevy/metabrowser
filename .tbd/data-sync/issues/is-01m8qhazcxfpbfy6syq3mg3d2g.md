---
type: is
id: is-01m8qhazcxfpbfy6syq3mg3d2g
title: Docs reads its narrowed comparison through the keep
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
delegate: claude-code@spud10
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
hold: null
hold_until: null
created_at: 2026-12-01T00:51:07.292Z
updated_at: 2026-12-01T00:51:17.589Z
started_at: 2026-12-01T00:51:17.588Z
---
The Docs tab read its comparison (group=type:docs) on every mount, at an address nothing prefetched. Read it through the document's comparison keep, prefetched once the page knows the comparison changes a document.
