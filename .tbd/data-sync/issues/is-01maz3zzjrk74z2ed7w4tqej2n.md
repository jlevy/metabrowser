---
type: is
id: is-01maz3zzjrk74z2ed7w4tqej2n
title: "Implement mb-fs7w: darker View on GitHub button, header alignment, self-centered SVGs, and unified x-height optical vertical alignment"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-28-optical-vertical-alignment-and-github-button.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-28T20:03:14.634Z
updated_at: 2026-12-28T21:26:19.490Z
started_at: 2026-12-28T20:03:56.937Z
closed_at: 2026-12-28T21:26:19.490Z
close_reason: Implemented Phases 1-2 of optical vertical alignment and View on GitHub polish; verified 148 combined unit/Chrome checks and 201 bytes under startup script budget on stack/cosmetic-6-optical-alignment
resolution: null
duplicate_of: null
---
Implement Phases 1 and 2 of plan-2026-12-28-optical-vertical-alignment-and-github-button.md using the spec's recommended defaults: full --text ink on .counterpart-open, remove .counterpart-mark -1px translate, align .view-header-icon + repo title + .view-header-end on one optical centerline, normalize the 8 off-center SVG viewBox origins, fix issue-page.js counterpart placement, unify all buttons/chips/tabs/badges/menus and outside-button inline icons on --text-box-trim (ex alphabetic) + --text-box-trim-caps (cap alphabetic) retiring ad-hoc offsets, update design-system.md & design-system-icons.md, and add static + Chrome gates.
