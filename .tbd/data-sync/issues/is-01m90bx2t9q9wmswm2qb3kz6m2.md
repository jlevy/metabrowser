---
type: is
id: is-01m90bx2t9q9wmswm2qb3kz6m2
title: Synchronize link-card Chrome assertions with optional metadata arrival
kind: bug
status: in_progress
priority: 1
version: 6
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47316151949/job/144983616548
    at: 2026-12-04T11:09:48.931Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1076
    at: 2026-12-04T11:29:21.511Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47326598970
    at: 2026-12-04T11:37:09.401Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
child_order_hints:
  - is-01m90datjwnazgnrk5tmvy4xv4
hold: null
hold_until: null
created_at: 2026-12-04T11:09:19.047Z
updated_at: 2026-12-04T11:37:09.402Z
started_at: 2026-12-04T11:09:48.491Z
---
Full verify on the release tree repeatedly exposed a file link hover whose name rendered on schedule but whose optional size had not arrived at the last-rest snapshot. Diagnose the metadata timing and preserve required appearance, identity, stability and size coverage without using a fixed sleep or weakening a user-facing invariant.
