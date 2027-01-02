---
type: is
id: is-01mba8b2yhqvtjvfcfbd43ww38
title: "PR #1442 C2: Clear METABROWSER_PURE_YAML in tests/test_doctor.py for hermeticity under ambient METABROWSER_PURE_YAML=1"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-b363bfc9@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
created_at: 2027-01-02T03:50:51.592Z
updated_at: 2027-01-02T03:51:04.009Z
started_at: 2027-01-02T03:51:04.006Z
---
Review C (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587862672), severity: Low, location: tests/test_doctor.py:175-180,934-946. Clear METABROWSER_PURE_YAML via monkeypatch.delenv in _metab() so test_doctor.py passes 96/96 under ambient METABROWSER_PURE_YAML=1.
