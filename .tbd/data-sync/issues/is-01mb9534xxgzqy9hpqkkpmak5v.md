---
type: is
id: is-01mb9534xxgzqy9hpqkkpmak5v
title: Eliminate raw-Markdown flash on Conversation load by batching/staging inert KPress fragments before paint
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-30-realtime-agent-conversations-and-telemetry.md
labels: []
dependencies: []
parent_id: is-01mb952fytgqfdhzvfczxjbdmk
created_at: 2027-01-01T17:34:51.324Z
updated_at: 2027-01-01T17:34:51.324Z
---
Root cause in conversation.js (lines 555-618, 957-1025): eventRow() mounts raw Markdown text directly into the live DOM and only afterwards triggers IntersectionObserver -> renderFragment(), issuing N sequential POST /api/render-fragment calls that replace each block one-by-one and produce a visible unformatted-to-formatted reflow flash. Fix: render inert KPress HTML fragments in a single server-side batch on /api/plugin/agents/conversation (cached by content hash) for the initial viewport window and/or stage initial visible fragments off-screen before atomic reveal per docs/design-system.md Principle #6.
