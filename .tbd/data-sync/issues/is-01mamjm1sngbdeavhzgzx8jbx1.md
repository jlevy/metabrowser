---
type: is
id: is-01mamjm1sngbdeavhzgzx8jbx1
title: Replace page-shaped fileQuestionMark icon on PR "Status unavailable" badge with status question-mark glyph
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
hold: null
hold_until: null
created_at: 2026-12-24T17:47:13.588Z
updated_at: 2026-12-24T20:08:20.664Z
started_at: 2026-12-24T20:08:20.664Z
---
status_unavailable in src/metabrowser/builtin_plugins/github/pull-readiness.js currently uses Lucide file-question-mark (a ? inside a folded page icon), which places a document/file silhouette inside a PR status badge and reads as unknown file rather than unknown status. Replace it with a status-appropriate question-mark glyph (Lucide circle-question-mark / circle-help, matching circle-x, circle-check, circle-dashed, circle-slash, circle-stop), and update docs/design-system-icons.md, icon-catalog.yaml, docs/project/architecture/arch-plugin-github-interface.md, and any tests referencing fileQuestionMark.
