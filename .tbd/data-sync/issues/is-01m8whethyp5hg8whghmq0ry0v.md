---
type: is
id: is-01m8whethyp5hg8whghmq0ry0v
title: Bound pull record transport and reconcile unread refresh acknowledgements
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-03T01:11:30.365Z
created_at: 2026-12-02T23:29:25.545Z
updated_at: 2026-12-03T01:11:30.365Z
started_at: 2026-12-02T23:29:27.146Z
closed_at: 2026-12-03T01:11:30.365Z
close_reason: null
resolution: null
duplicate_of: null
---
The pull detail controller retains a poll and suppresses new reads while a refresh acknowledgement is outstanding. Give the owned page record a transport deadline sized for its intentional full/core waits and bounded record body. When a refresh acknowledgement is lost, release the active state and reconcile the authoritative pull record before another attempt. Preserve the operation origin, current content, and separately owned comparison work.

## Notes

The pull-request record fix is published in draft https://github.com/jlevy/metabrowser/pull/1025 at b97aa808fa3ebab09a8ef7a6691d60f67eb4538e. It is the upper layer of formal stack #1026, based on #1024 at 8c7d0fb0e81f77a3585250c9ae2c9185857122cb. Local checks passed for 17 focused cases, all seven pull-page golden commands, and full lint. The isolated Metabrowser API validated all four guided steps and nine references against these pins. Hosted CI supplies the remaining full verification. The unavailable external scratch volume precluded a full local install and verify before draft publication.
