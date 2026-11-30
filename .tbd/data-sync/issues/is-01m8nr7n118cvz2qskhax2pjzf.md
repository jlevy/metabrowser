---
type: is
id: is-01m8nr7n118cvz2qskhax2pjzf
title: Defer closed Folder Overview Details rendering during indexing
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8nqnyk2ktp1bbhp46wv7kwp
hold: null
hold_until: null
created_at: 2026-11-30T08:13:09.536Z
updated_at: 2026-11-30T08:13:10.218Z
started_at: 2026-11-30T08:13:10.217Z
---
The closed Details table was rebuilt during catalog refreshes. Keep the newest model and reconcile detail rows when the panel is opened, with visible summary, keyboard focus and closing motion preserved. Check first-open cost and full paired release timings on the merged candidate.
