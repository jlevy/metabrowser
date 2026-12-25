---
type: is
id: is-01m8jv0z5ev0pj4cmwqwrjzqk9
title: Wait for a visible PR file before testing its navigation click
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hsk1j3j63phape41hbvq5f
created_at: 2026-11-29T05:04:12.973Z
updated_at: 2026-12-25T01:49:56.237Z
closed_at: 2026-11-29T05:44:03.430Z
close_reason: "Resolved in #941 through 68b86833. Astra verified the exact final head in review L, and Linux and macOS CI passed. The guided reviews and disposition replies are published."
resolution: null
duplicate_of: null
---
The existing Chromium navigation reveal test must click an actually visible row after virtualized scrolling settles. Preserve post-click ownership and scroll assertions.
