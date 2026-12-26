---
type: is
id: is-01masa52392w5c7s90snttpeyb
title: Compact horizontal padding on left-nav tab bar (.nav-tabs) without changing main-view tabs
kind: bug
status: closed
priority: 2
version: 4
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-26T13:55:25.925Z
updated_at: 2026-12-26T15:04:43.773Z
started_at: 2026-12-26T14:04:27.289Z
closed_at: 2026-12-26T15:04:43.773Z
close_reason: "Merged to main in PR #1252 (merge commit af7d3e6d33e3047e8e9d015b403c455afa018754, PR CI 51963424630 and main CI 51964458924 passed; Reviews A and B addressed)"
resolution: null
duplicate_of: null
---
Make left-nav tab horizontal padding (.tab-bar.nav-tab-bar) contextual to the nav pane's width (compact when the nav column is narrow/default so Files, Pulls, Issues, and Commits sit comfortably without excessive separation or premature wrapping, expanding up to --file-tab-padding-x when the nav column is dragged wide), while keeping main-view .tab-bar tabs at --file-tab-padding-x unchanged.
