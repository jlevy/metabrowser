---
type: is
id: is-01mb9hv3x4eq18gh65m2mdb2d3
title: "Reorganize nav title bar: place info button beside root name, cloud/meter beside gear, and move refresh into cloud popover"
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-unified-text-width-measure.md
labels: []
dependencies: []
parent_id: is-01mb9dv7q9ecbdxf4t65n6evfj
review: null
created_at: 2027-01-01T21:17:39.619Z
updated_at: 2027-01-01T23:59:57.035Z
closed_at: 2027-01-01T23:59:57.035Z
close_reason: "Atomically merged 7-PR UI and Typography Stack #1416 (#1414, #1415, #1420, #1421, #1422, #1424, #1425) into main (9069a5f)"
resolution: null
duplicate_of: null
---
Reorganize the nav title bar (.app-header): (1) move the refresh button out of the header bar and into the cloud/activity-meter dropdown popover, immediately to the right of the 'Work offline' button; (2) move the [i] info button directly to the right of the repo/folder root name so it clearly scopes to checkout info; (3) right-align the cloud/activity-meter button directly to the left of the gear settings button. Update docs/design-system.md and live headless Chrome tests.
