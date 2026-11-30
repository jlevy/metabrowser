---
type: is
id: is-01m8nmghy704br9hr7dbm8dn0a
title: "PR #977 A1: Register both front matter Chrome lifecycle checks"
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
created_at: 2026-11-30T07:08:06.982Z
updated_at: 2026-11-30T07:19:32.287Z
started_at: 2026-11-30T07:08:09.060Z
closed_at: 2026-11-30T07:19:32.286Z
close_reason: "Addressed and confirmed in the reviewed f75548b8a head of PR #977. Chrome lifecycle registration, delayed scrollport focus, and the public SDK entry are covered."
resolution: null
duplicate_of: null
---
Include both served Chrome modules in the mandatory process-group lifetime checks. Give the Tree scenario an explicit timeout covering browser and profile teardown.
