---
type: is
id: is-01m8p7ensc0ntk0y5f81e59htg
title: One unreadable directory must not freeze live updates for the whole root, and the stream must say so truthfully
kind: bug
status: open
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
labels: []
dependencies: []
parent_id: is-01m0r7eg6f4a4xee33ryv8sjfs
created_at: 2026-11-30T12:39:08.325Z
updated_at: 2026-12-27T15:42:45.088Z
---
Fdu swap stack 4h, from the 2026-11-30 end-to-end check (B3). With one unreadable directory under a served root, the Python watcher stops (watchfiles raises PermissionError; the watcher does not pass ignore_permission_denied), logs a traceback, and no live change anywhere in the root is delivered again; /api/capabilities still reports events.stream 'polling' though nothing polls; the browser shows nothing. fdu's observed open fails and the adapter reopens unobserved (same user outcome). Fix the Python provider so live updates continue for the readable parts (report the unreadable path as an issue), make events.stream truthful (off/degraded when nothing delivers changes), add a provider conformance case (live change beside an unreadable directory is observed; fdu an expected difference under F3 until upstream), and a browser-visible note is a follow-up bead.
