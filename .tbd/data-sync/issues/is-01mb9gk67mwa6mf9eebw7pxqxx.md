---
type: is
id: is-01mb9gk67mwa6mf9eebw7pxqxx
title: "Let wrapped PR and Issue titles flow full width below upper-right #number in nav column and page headers"
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-unified-text-width-measure.md
labels: []
dependencies: []
parent_id: is-01mb9dv7q9ecbdxf4t65n6evfj
review: null
created_at: 2027-01-01T20:55:51.263Z
updated_at: 2027-01-01T23:59:57.028Z
closed_at: 2027-01-01T23:59:57.028Z
close_reason: "Atomically merged 7-PR UI and Typography Stack #1416 (#1414, #1415, #1420, #1421, #1422, #1424, #1425) into main (9069a5f)"
resolution: null
duplicate_of: null
---
Replace the two-column flex/grid layout that creates dead trailing whitespace beside wrapped PR and Issue titles (in the nav column, PR/Issue page headers, and any sibling list rows) with a clean inline-end float / wrap-around layout so line 1 leaves breathing room for the upper-right #number while lines 2+ span the full available width. Document in docs/design-system.md and verify with live headless Chrome line-box measurements.
