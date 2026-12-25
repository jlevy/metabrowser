---
type: is
id: is-01m8j7yys1ydcfr2d07nsgants
title: Keep scoped browser paths and event streams aligned with their contracts
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hsk0z0medz8myn1ftjdyyx
created_at: 2026-11-28T23:31:04.086Z
updated_at: 2026-12-25T01:49:53.361Z
closed_at: 2026-11-29T05:44:03.407Z
close_reason: "Resolved in #941 through 68b86833. Astra verified the exact final head in review L, and Linux and macOS CI passed. The guided reviews and disposition replies are published."
resolution: null
duplicate_of: null
---
Qualified browser Git path failures need reader-facing sentences and the EventSource regression must check the same helper the app now uses. Tracked after integration job 141153218910.
