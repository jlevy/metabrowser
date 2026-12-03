---
type: is
id: is-01m8ymnzbyyp72ptypyxfthn93
title: Pass every staged browser file to the Biome pre-commit check
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-03T19:04:14.461Z
updated_at: 2026-12-03T19:04:14.461Z
---
On a multi-file browser change, the Lefthook Biome command invoked make biome-fix on the first staged file and Make treated later files as targets. Verify argument expansion, keep the scope limited to files the project lints, and add a check that two staged browser files both reach Biome. The affected UI branches used repository-wide formatting/lint and hosted gates.
