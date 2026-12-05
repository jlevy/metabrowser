---
type: is
id: is-01m93q2r5ycemnj23gvjvbxy8r
title: Route Agents chart colors through the shared palette contract
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1081
    at: 2026-12-05T18:34:14.308Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
created_at: 2026-12-05T18:22:22.388Z
updated_at: 2026-12-05T18:34:14.309Z
started_at: 2026-12-05T18:23:11.895Z
---
The Agents model palette reads the shell-private METABROWSER_SETTINGS object directly. Expose the existing distribution palette through the public SDK or CSS contract and use it in Agents, with browserless coverage of the end-to-end color path.
