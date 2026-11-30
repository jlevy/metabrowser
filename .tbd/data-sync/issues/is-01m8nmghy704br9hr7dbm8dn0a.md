---
type: is
id: is-01m8nmghy704br9hr7dbm8dn0a
title: "PR #977 A1: Register both front matter Chrome lifecycle checks"
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8n5ncgdmwhp9h4tc7p23dr9
hold: null
hold_until: null
created_at: 2026-11-30T07:08:06.982Z
updated_at: 2026-11-30T07:08:09.062Z
started_at: 2026-11-30T07:08:09.060Z
---
Include both served Chrome modules in the mandatory process-group lifetime checks. Give the Tree scenario an explicit timeout covering browser and profile teardown.
