---
type: is
id: is-01ma8ek3kx80n81k0dxf4pena0
title: "PR #1131 B1: Pass anchored scrollTop into renderWindow() so DOM scrollHeight grows before scrollRoot.scrollTop assignment"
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
created_at: 2026-12-20T00:45:55.196Z
updated_at: 2026-12-20T00:51:45.892Z
started_at: 2026-12-20T00:46:02.172Z
closed_at: 2026-12-20T00:51:45.892Z
close_reason: "Fixed in b7248a53a: passed anchored scrollTop into renderWindow() so spacers/rows grow DOM scrollHeight before assigning scrollRoot.scrollTop; confirmed by tests/test_object_list_session.py::test_clamping_scroll_top_preserves_anchor_on_bottom_prepend and test_virtualized_scroll_avoids_rebuilds_and_large_prepend_mounts_anchor."
resolution: null
duplicate_of: null
---
Severity: High (PR #1131, Review B: https://github.com/jlevy/metabrowser/pull/1131#pullrequestreview-6427325799). Where: src/metabrowser/static/object-list.js:1524-1551, 1348-1426. Pass optional scrollTop override into renderWindow() so spacers/rows grow DOM scrollHeight before assigning scrollRoot.scrollTop = anchored, preventing real-browser CSSOM clamping on live prepends near the bottom of the list.
