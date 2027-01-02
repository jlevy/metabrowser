---
type: is
id: is-01mbaxhr4ez8z6qf4k4bet5878
title: Show avatar only (drop truncated author name) in Overview Recent Activity rows
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2027-01-02T10:01:29.995Z
updated_at: 2027-01-02T10:18:40.902Z
started_at: 2027-01-02T10:01:55.946Z
closed_at: 2027-01-02T10:18:40.902Z
close_reason: "Implemented, reviewed locally before push, passed 22/22 CI in 5m49s on first push, and squash-merged in PR #1485: Overview Recent Activity rows now render icon-only mb.actorIdentity avatars (preserving <img> nodes, person-glyph fallback, aria-label, and data-tip-text hover tooltip) without visible author names, and dead truncation CSS is removed."
resolution: null
duplicate_of: null
---
On the main repository overview page under Recent Activity, author names next to profile icons for recent commits and PRs never fit cleanly. Drop the visible author name text and show only the profile icon (keeping accessible label/tooltip and full author details once clicked into).
