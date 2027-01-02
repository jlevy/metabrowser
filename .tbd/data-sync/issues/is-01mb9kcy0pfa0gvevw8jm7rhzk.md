---
type: is
id: is-01mb9kcy0pfa0gvevw8jm7rhzk
title: Reduce Errors tab noise by excluding routine git rev-parse --verify probes and showing correlated connectivity probes
kind: bug
status: closed
priority: 2
version: 2
labels: []
dependencies: []
parent_id: is-01mb9kc18h4y42dmy02w3wzfzr
review: null
created_at: 2027-01-01T21:44:51.987Z
updated_at: 2027-01-02T00:30:02.126Z
closed_at: 2027-01-02T00:30:02.126Z
close_reason: "Merged in PR #1431 (Stack #1434)"
resolution: null
duplicate_of: null
---
In event_log / event-log-views.js, classify expected git rev-parse --verify exit-1 existence checks under not_failures instead of top errors, and render correlated connectivity probe spans (both reachable and failed) alongside connectivity.transition marks at the top of the Errors tab.
