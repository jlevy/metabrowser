---
type: is
id: is-01m8t62mgcbfh8ymbd6cszsymm
title: "PR #1003 C7: the event bus should resync only on InventoryContractError from changes()"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t622zmmt3m5anpvpzsys6p
hold: null
hold_until: null
created_at: 2026-12-02T01:32:02.955Z
updated_at: 2026-12-02T01:33:51.272Z
started_at: 2026-12-02T01:33:51.272Z
---
Suggestion. Plan step 1.2 and A Failed Root. Resync every connection when changes() raises InventoryContractError (the class _resync_unprojected handles); keep log-and-backoff for any other exception. Review C on #1003: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331588812
