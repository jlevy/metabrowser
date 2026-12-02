---
type: is
id: is-01m8wbtvy5zncwsb879cv5b6m3
title: Report Pulls refresh failures through shared operational status and logs
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/design-system.md
labels: []
dependencies: []
parent_id: is-01m8qpz55dg7wmd9d9528g1e2c
created_at: 2026-12-02T21:51:08.741Z
updated_at: 2026-12-02T21:51:08.741Z
---
Distinguish temporary pull-list refresh failures from advisories about the document or pull request. Keep the last usable list, map typed failure causes to concise copy and an available remedy in shared navigation status, and record bounded structured diagnostics in the existing operational event log. Check the live kpress failure and pin the visible state, reset behavior, and emitted event in existing CLI and browserless goldens.
