---
type: is
id: is-01mb9534xxgzqy9hpqkkpmak5v
title: Eliminate raw-Markdown flash on Conversation load by batching/staging inert KPress fragments before paint
kind: bug
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1417
    at: 2027-01-01T20:27:50.536Z
delegate: antigravity-e30a6004@spud10.local
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
hold: null
hold_until: null
created_at: 2027-01-01T17:34:51.324Z
updated_at: 2027-01-01T20:27:50.541Z
started_at: 2027-01-01T19:49:46.683Z
---
Root cause in conversation.js (lines 555-618, 957-1025): eventRow() mounts raw Markdown text directly into the live DOM and only afterwards triggers IntersectionObserver -> renderFragment(), issuing N sequential POST /api/render-fragment calls that replace each block one-by-one and produce a visible unformatted-to-formatted reflow flash. Fix: render inert KPress HTML fragments in a single server-side batch on /api/plugin/agents/conversation (cached by content hash) for the initial viewport window and/or stage initial visible fragments off-screen before atomic reveal per docs/design-system.md Principle #6.
