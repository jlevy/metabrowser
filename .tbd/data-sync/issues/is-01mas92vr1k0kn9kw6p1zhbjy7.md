---
type: is
id: is-01mas92vr1k0kn9kw6p1zhbjy7
title: "Chrome flake: a file row redrawn while its tooltip is read fails the pulls stacks test"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T13:36:45.313Z
updated_at: 2026-12-26T13:36:45.313Z
---
CI run 51953886563, job chrome (3.13, 3/8), 2026-12-26: test_the_pulls_stack_groups_share_the_stack_menus_design_in_chrome. FILE_TIPS notices that the tree redrew the row during its reading (kept: false) and fails; it should read again, bounded. Every tooltip value was right.
