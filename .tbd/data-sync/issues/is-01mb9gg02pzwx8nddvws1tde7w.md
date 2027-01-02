---
type: is
id: is-01mb9gg02pzwx8nddvws1tde7w
title: Wrap URLs cleanly at slash breakpoints across all dropdown menus and popovers
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-unified-text-width-measure.md
labels: []
dependencies: []
parent_id: is-01mb9dv7q9ecbdxf4t65n6evfj
review: null
created_at: 2027-01-01T20:54:06.657Z
updated_at: 2027-01-01T23:59:57.023Z
closed_at: 2027-01-01T23:59:57.023Z
close_reason: "Atomically merged 7-PR UI and Typography Stack #1416 (#1414, #1415, #1420, #1421, #1422, #1424, #1425) into main (9069a5f)"
resolution: null
duplicate_of: null
---
Audit every dropdown menu, popover, and narrow container displaying URLs (starting with the GitHub dropdown menu on pull request pages such as /pull/<n>/... and comparing with the branch menu in the nav column). Unify URL wrapping (clean breakpoints at slashes via <wbr> / overflow-wrap without horizontal scrolling) as a shared design-system pattern, document in docs/design-system.md, and add live headless Chrome zero-overflow invariants.
