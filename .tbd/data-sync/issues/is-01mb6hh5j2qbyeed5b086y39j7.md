---
type: is
id: is-01mb6hh5j2qbyeed5b086y39j7
title: Add mb.fetchPluginDataStream and mb.createTallyProgress browser SDK primitives
kind: feature
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-31-progressive-plugin-tallies.md
delegate: antigravity-c7a72ff5@spud10.local
labels: []
dependencies: []
parent_id: is-01mb6hh2g9yxpj7yvt3nc1tjwq
hold: null
hold_until: null
created_at: 2026-12-31T17:14:30.333Z
updated_at: 2027-01-01T20:47:56.217Z
started_at: 2027-01-01T20:47:56.215Z
---

## Notes

Design review (2027-01-01): keep one persistent .mb-delayed-loading outer wrapper in createTallyProgress so Tier 1->Tier 2 never resets --loading-state-delay; allow Tier 2 on total>0 (e.g. 0 of 861 commits scanned); omit trailing space when verb==='' in formatIndexProgressText (SoftSchema #1363 alignment); match fetchPluginData Error & {status, payload} contract (no RequestError class); register createTallyProgress in tests/dom/reader-message-literals.mjs.
