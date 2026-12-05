---
type: is
id: is-01m93nnatc1yk63r2qrg8mbb3g
title: Migrate stack comparison and branch chooser loading to shared progress indicators
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/design-system.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
created_at: 2026-12-05T17:57:34.154Z
updated_at: 2026-12-05T17:57:34.154Z
---
Replace visible stack Fetching/Waiting PR-number lists and branch chooser Fetching/Loading text with the appropriate existing shared progress presentation. Initial comparison/content absent uses case 2, retained content getting updates uses case 3, and quick waits remain quiet. Keep meaningful accessibility, exact pending/ref/stack semantics, warnings, and actionable failures. Include the named regressions in the shared progress PR.
