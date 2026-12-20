---
type: is
id: is-01ma8ek46rzr44p7ts16jwtv3m
title: "PR #1131 B2: Make store.subscribe() unsubscribe closure idempotent and verify listener-bucket identity"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-8678f97a@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8ejsvfzef5jfyww736n1f5
hold: null
hold_until: null
review: null
created_at: 2026-12-20T00:45:55.799Z
updated_at: 2026-12-20T00:51:46.256Z
started_at: 2026-12-20T00:46:02.570Z
closed_at: 2026-12-20T00:51:46.256Z
close_reason: "Fixed in b7248a53a: made store.subscribe() unsubscribe closure idempotent with active flag and bucket identity guard; confirmed by tests/test_object_store_session.py::test_subscribe_unsubscribe_is_idempotent_and_preserves_later_subscribers."
resolution: null
duplicate_of: null
---
Severity: High (PR #1131, Review B: https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6427325799). Where: src/metabrowser/static/plugin-sdk-views.js:4857-4880. Guard subscribe() unsubscribe closure with active flag and check objectListeners.get(key) === bucket && bucket.size === 0 before deleting from objectListeners and re-adding to evictableByType.
