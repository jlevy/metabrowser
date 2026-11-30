---
type: is
id: is-01m8nmgjg2w36napa53aa1s9wn
title: "PR #977 A2: Transfer focus after a delayed scroll pane opens"
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8n5ncgdmwhp9h4tc7p23dr9
hold: null
hold_until: null
created_at: 2026-11-30T07:08:07.553Z
updated_at: 2026-11-30T07:19:32.300Z
started_at: 2026-11-30T07:08:09.074Z
closed_at: 2026-11-30T07:19:32.300Z
close_reason: "Addressed and confirmed in the reviewed f75548b8a head of PR #977. Chrome lifecycle registration, delayed scrollport focus, and the public SDK entry are covered."
resolution: null
duplicate_of: null
---
If a reader Tabs into an excerpt while data is pending, hand focus to the loaded scrollport only while its panel still owns focus.
