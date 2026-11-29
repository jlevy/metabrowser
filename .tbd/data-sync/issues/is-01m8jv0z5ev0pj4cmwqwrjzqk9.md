---
type: is
id: is-01m8jv0z5ev0pj4cmwqwrjzqk9
title: Wait for a visible PR file before testing its navigation click
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-28-shared-navigation-history.md
labels: []
dependencies: []
parent_id: is-01m8hsk1j3j63phape41hbvq5f
created_at: 2026-11-29T05:04:12.973Z
updated_at: 2026-11-29T05:04:12.973Z
---
The existing Chromium navigation reveal test must click an actually visible row after virtualized scrolling settles. Preserve post-click ownership and scroll assertions.
