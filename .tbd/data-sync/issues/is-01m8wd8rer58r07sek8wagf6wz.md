---
type: is
id: is-01m8wd8rer58r07sek8wagf6wz
title: Find why an active repository's current pull request can be missing from the native Pulls list
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/design-system.md
labels: []
dependencies: []
parent_id: is-01m8qpz55dg7wmd9d9528g1e2c
created_at: 2026-12-02T22:16:12.502Z
updated_at: 2026-12-02T22:16:12.502Z
---
A current pull request is absent in a live native window. Compare the authoritative provider result with the served catalog, panel filters, refresh state and event log. Identify the actual stale-data path before changing refresh behavior. Preserve the last usable list and surface typed failures using the shared status system.
