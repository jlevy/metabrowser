---
type: is
id: is-01m8wd8rer58r07sek8wagf6wz
title: Find why an active repository's current pull request can be missing from the native Pulls list
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/design-system.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qpz55dg7wmd9d9528g1e2c
hold: null
hold_until: null
review: null
created_at: 2026-12-02T22:16:12.502Z
updated_at: 2026-12-02T22:28:18.538Z
started_at: 2026-12-02T22:28:17.756Z
closed_at: 2026-12-02T22:28:18.537Z
close_reason: Restored the running native app’s catalog on a compatible runtime and verified the missing pull request appeared.
resolution: null
duplicate_of: null
---
A current pull request is absent in a live native window. Compare the authoritative provider result with the served catalog, panel filters, refresh state and event log. Identify the actual stale-data path before changing refresh behavior. Preserve the last usable list and surface typed failures using the shared status system.

## Notes

The running native app retained a CLI that supported f03 after its existing shared cache advanced to f04. Refresh failure kept old rows. Saved runtime reselection and a normal restart used a compatible CLI; post-restart catalog refresh succeeded and the reported pull request and full stack comparison were present. Old and new runtime evidence is retained in private app diagnostics. Product-level typed layout mismatch and launch verification are tracked in mb-71qm.
