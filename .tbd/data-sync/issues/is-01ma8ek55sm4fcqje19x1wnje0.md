---
type: is
id: is-01ma8ek55sm4fcqje19x1wnje0
title: "PR #1131 B4: Track proj.disposed in disposeProjection() to guarantee at-most-once source.dispose()"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-8678f97a@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8ejsvfzef5jfyww736n1f5
hold: null
hold_until: null
review: null
created_at: 2026-12-20T00:45:56.792Z
updated_at: 2026-12-20T00:51:46.999Z
started_at: 2026-12-20T00:46:03.292Z
closed_at: 2026-12-20T00:51:46.999Z
close_reason: "Fixed in b7248a53a: tracked ActiveProjection.disposed in disposeProjection(), snapshotted activeProjections during invalidateScope(), and marked invalidatedWhileHeld before notifying listeners; confirmed by tests/test_object_store_session.py::test_projection_dispose_is_at_most_once_on_sync_release_during_invalidation."
resolution: null
duplicate_of: null
---
Severity: Low (PR #1131, Review B: https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6427325799). Where: src/metabrowser/static/plugin-sdk-views.js:4588-4597, 4654-4675. Track disposed flag on ActiveProjection and short-circuit disposeProjection() when already disposed; mark invalidatedWhileHeld before notifying listeners in invalidateScope().
