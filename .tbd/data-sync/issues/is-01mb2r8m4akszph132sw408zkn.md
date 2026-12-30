---
type: is
id: is-01mb2r8m4akszph132sw408zkn
title: "CI flake: test_golden_a_checkouts_pull_requests 'started' snapshot races with refresh completion"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-30T05:55:12.649Z
updated_at: 2026-12-30T05:55:12.649Z
---
Observed on main CI run 52688951762 (unit 3.14, 2/2; 3.12, 3.13, 3.14t passed). tests/test_cli_github_checkout_golden.py:285 recorded comparison already populated inside the 'started' 202 response instead of null.
