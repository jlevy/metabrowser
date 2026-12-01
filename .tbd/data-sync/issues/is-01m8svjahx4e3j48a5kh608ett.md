---
type: is
id: is-01m8svjahx4e3j48a5kh608ett
title: GitHub stack navigation stays loading when member refresh does not start
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T22:28:22.713Z
updated_at: 2026-12-01T22:28:45.970Z
started_at: 2026-12-01T22:28:45.969Z
---
First opening a stack’s changed files leaves cold member requests in an automatic no-op refresh loop. Load missing members using the same rules as the stack page and terminate waiting when further background work cannot yield a comparison.
