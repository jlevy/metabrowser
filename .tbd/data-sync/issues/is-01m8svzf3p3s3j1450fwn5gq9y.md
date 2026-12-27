---
type: is
id: is-01m8svzf3p3s3j1450fwn5gq9y
title: Chrome CI times out opening the top pull from the Pulls tab
kind: bug
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
created_at: 2026-12-01T22:35:33.366Z
updated_at: 2026-12-27T15:40:24.492Z
---
Main CI run 46742322061, head e37ddaf90, failed nav-reveal in the 3.13 and 3.14t Chrome lanes waiting for a /pull/ path. Reproduce the state that holds the transition and fix the guard or fixture at its source.
