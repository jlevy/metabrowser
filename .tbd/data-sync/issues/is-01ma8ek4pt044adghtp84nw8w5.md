---
type: is
id: is-01ma8ek4pt044adghtp84nw8w5
title: "PR #1131 B3: Use isNewerGeneration() for put() facet-lane revision ordering and reject NaN/Infinity"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-8678f97a@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8ejsvfzef5jfyww736n1f5
hold: null
hold_until: null
review: null
created_at: 2026-12-20T00:45:56.313Z
updated_at: 2026-12-20T00:51:46.621Z
started_at: 2026-12-20T00:46:02.937Z
closed_at: 2026-12-20T00:51:46.621Z
close_reason: "Fixed in b7248a53a: replaced inline facet revision checks with isNewerGeneration(revision, prev.revision) and rejected non-finite numbers (NaN/Infinity); confirmed by tests/test_object_store_session.py::test_facet_revision_ordering_handles_epoch_seq_and_rejects_non_finite."
resolution: null
duplicate_of: null
---
Severity: Medium (PR #1131, Review B: https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6427325799). Where: src/metabrowser/static/plugin-sdk-views.js:4350-4373, 4794-4820. Replace inline numeric-only facet revision checks with isNewerGeneration(revision, prev.revision) so <epoch>:<seq> pairs and NaN/Infinity are handled consistently across summary and facet lanes.
