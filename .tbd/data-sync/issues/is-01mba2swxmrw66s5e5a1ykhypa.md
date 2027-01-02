---
type: is
id: is-01mba2swxmrw66s5e5a1ykhypa
title: "PR #1441 A2: Sound non-SoftSchema kind=other classifier and offer.py scanner edge cases"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-45dc2c15@spud10.local
labels: []
dependencies: []
parent_id: is-01mba121fmzrp11m6a1by0zn8s
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:14:05.472Z
updated_at: 2027-01-02T03:10:26.547Z
started_at: 2027-01-02T02:14:18.899Z
closed_at: 2027-01-02T03:10:26.547Z
close_reason: "Fixed A2 in 184aac13c: sound may_be_record_bytes() classifier in indexer.py/routes.py and offer.py scanner fixes; confirmed by test_sound_kind_other_classifier_matches_softschema_on_all_edge_cases and test_offer_scanner_edge_cases_utf8_pointer_boundary_and_pinned_alignment"
resolution: null
duplicate_of: null
---
Severity: High. PR #1441. Review A (https://github.com/jlevy/metabrowser/pull/1441#pullrequestreview-6587392196). Locations: src/metabrowser/builtin_plugins/softschema/offer.py:147-159,230-269,395-594,815-824 and indexer.py:1081-1082. Replace 4 KiB heuristic exclusion in indexer.py with sound full-file <=1 MiB classifier matching softschema==0.11.0 and fix YAML/Markdown/BOM edge cases in offer.py.
