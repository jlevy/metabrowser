---
type: is
id: is-01manbfb9apambwjr4rjvhkbwd
title: Lower KPress TOC auto thresholds (TOC_MIN_HEADINGS=5, TOC_MIN_WORDS=400) so README and medium docs show TOC
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
hold: null
hold_until: null
review: null
created_at: 2026-12-25T01:01:33.862Z
updated_at: 2026-12-25T12:47:33.423Z
started_at: 2026-12-25T01:03:20.740Z
closed_at: 2026-12-25T12:47:33.423Z
close_reason: "Landed on main in formal Stack #1197 (#1195, #1196, #1198, #1199, #1206, #1207, #1208, #1210, #1211, #1224)"
resolution: null
duplicate_of: null
---
Pass TOC_MIN_HEADINGS=5 and TOC_MIN_WORDS=400 from kpress_adapter.py into KPressRenderRequest so repository READMEs (e.g. 9 headings, 797 words) and 5-section guides show a TOC while short notes stay uncluttered.
