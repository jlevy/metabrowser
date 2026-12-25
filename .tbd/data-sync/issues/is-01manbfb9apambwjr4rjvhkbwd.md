---
type: is
id: is-01manbfb9apambwjr4rjvhkbwd
title: Lower KPress TOC auto thresholds (TOC_MIN_HEADINGS=5, TOC_MIN_WORDS=400) so README and medium docs show TOC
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
created_at: 2026-12-25T01:01:33.862Z
updated_at: 2026-12-25T01:03:20.741Z
started_at: 2026-12-25T01:03:20.740Z
---
Pass TOC_MIN_HEADINGS=5 and TOC_MIN_WORDS=400 from kpress_adapter.py into KPressRenderRequest so repository READMEs (e.g. 9 headings, 797 words) and 5-section guides show a TOC while short notes stay uncluttered.
