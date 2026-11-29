---
type: is
id: is-01m8jk3wwkpssf5hzt14qa1k6k
title: Run hosted complete make verify for the repaired Pulls keyboard fixture
kind: task
status: in_progress
priority: 1
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T02:46:00.333Z
updated_at: 2026-11-29T02:46:13.676Z
started_at: 2026-11-29T02:46:13.670Z
---
In addition to unchanged-source 47fbd9526 attempt 2, run a separate isolated hosted complete make verify for exact test-only repair d4de5483b747af6c9d7016ab3ff78aad393e4aae. The source is remotely reachable; only tests/dom/github-pulls-stacks-chrome.mjs differs from its exact release-main base. Shipping/runtime/tooling code and dependency locks match source 47fbd9526. Use a new external worktree and verification-only workflow branch, retaining the trusted verify job and removing comparison. Do not mutate the original verification branch/run, root checkout, existing diagnostic branch, main, tags, releases, or publication. Report the run ID immediately and the complete result.
