---
type: is
id: is-01m8whethyp5hg8whghmq0ry0v
title: Bound pull record transport and reconcile unread refresh acknowledgements
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-02T23:29:25.545Z
updated_at: 2026-12-02T23:29:27.149Z
started_at: 2026-12-02T23:29:27.146Z
---
The pull detail controller retains a poll and suppresses new reads while a refresh acknowledgement is outstanding. Give the owned page record a transport deadline sized for its intentional full/core waits and bounded record body. When a refresh acknowledgement is lost, release the active state and reconcile the authoritative pull record before another attempt. Preserve the operation origin, current content, and separately owned comparison work.
