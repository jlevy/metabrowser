---
type: is
id: is-01m8xef6xywpvanappw4pdh1me
title: Show a safe exit highlight when live Pulls rows disappear
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-03T07:56:26.940Z
updated_at: 2026-12-03T07:56:26.940Z
---
Follow up on shared live-change highlighting. On a real refresh, a pull request can leave the active list when its state changes. Give that removal the shared yellow feedback while preserving virtual row geometry, reading anchor, filtering behavior, keyboard focus and accessible state. The existing Files collapse keeps a physical row until the animation ends and cannot be dropped into the virtual Pulls list directly. Evaluate a brief paint-only exit cue separately from retained and newly visible update highlighting. Leave filter switches and navigation quiet.
