---
type: is
id: is-01m93q2r5ycemnj23gvjvbxy8r
title: Route Agents chart colors through the shared palette contract
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
created_at: 2026-12-05T18:22:22.388Z
updated_at: 2026-12-05T18:22:22.388Z
---
The Agents model palette reads the shell-private METABROWSER_SETTINGS object directly. Expose the existing distribution palette through the public SDK or CSS contract and use it in Agents, with browserless coverage of the end-to-end color path.
