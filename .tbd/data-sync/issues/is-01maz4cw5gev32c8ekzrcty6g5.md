---
type: is
id: is-01maz4cw5gev32c8ekzrcty6g5
title: "Decision (tentative): Optical vertical alignment and View on GitHub polish (Q1-Q4)"
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-28-optical-vertical-alignment-and-github-button.md
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
review: null
created_at: 2026-12-28T20:10:17.135Z
updated_at: 2026-12-29T03:46:21.564Z
closed_at: 2026-12-29T03:46:21.564Z
close_reason: "Approved in maintainer browser review and merged into main via Stack #1278 (PRs #1281 at b6a41feb1 and #1282 at f68c8555a)."
resolution: null
duplicate_of: null
---
For maintainer review; mb-pkkb proceeds on these tentative answers until confirmed. See Open Questions in docs/project/specs/active/plan-2026-12-28-optical-vertical-alignment-and-github-button.md:
- Q1 (All-caps labels LIVE/MERGED/VT/OVERVIEW/ENTER under ex vs cap): Tentative = --text-box-trim (ex alphabetic) on all natural-case controls/badges (including .file-header-badge, .github-pull-badge, .github-pull-label) and --text-box-trim-caps (cap alphabetic) strictly on uppercase-only chrome (.tab-btn, .kbd, .tree-container-badge).
- Q2 (.counterpart-more chevron ink beside --text GitHub mark): Tentative = keep --muted at rest (rising to --text on hover/focus/open) so the primary --text GitHub mark leads (vs raising chevron to --text).
- Q3 (.folder-up arrow glyph): Tentative = switch Unicode ↑ to Lucide arrow-up SVG in Phase 2 if within 220 KB startup budget, else keep ↑ centered cleanly (vs always keeping text ↑).
- Q4 (Files tree row .tree-item icon centerline): Tentative = retire the -1.50px double lift so folder/file icons and .tree-toggle chevrons share one 0.00px axis centered on exMid.

## Notes

Confirmed with maintainer: Q1 resolved to a single unified token --text-box-trim: trim-both cap alphabetic (retiring --text-box-trim-caps) with --inline-icon-cap-align / --chip-check-cap-align for inline icons inside cap-trimmed controls (commit edc50dee3). Remaining tentative items: Q2 (.counterpart-more chevron stays --muted at rest), Q3 (.folder-up keeps centered ↑ within startup budget), Q4 (Files .tree-item retires the -1.50px double lift onto the shared 0.00px capMid axis).
