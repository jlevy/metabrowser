---
type: is
id: is-01m8xdc8pg0etps2wq8drjq02m
title: Share transient change highlighting across Files and Pulls
kind: feature
status: in_progress
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1046
    at: 2026-12-03T08:27:20.247Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47066490106
    at: 2026-12-03T08:27:20.248Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47066554416
    at: 2026-12-03T08:27:20.248Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47067865697
    title: Post-merge main CI
    at: 2026-12-03T08:36:13.559Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8xef6xywpvanappw4pdh1me
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: pending
review_changed_at: 2026-12-03T08:09:35.405Z
created_at: 2026-12-03T07:37:21.871Z
updated_at: 2026-12-03T08:36:13.560Z
started_at: 2026-12-03T07:39:10.663Z
---
Use one reusable live-change affordance for Files and Pulls. Briefly highlight visible pull request data changes from live or manual refresh, including updates to existing items. Preserve reading position. Cover additions, removals and meaningful updates, repeated identical data, initial load and reduced motion.
