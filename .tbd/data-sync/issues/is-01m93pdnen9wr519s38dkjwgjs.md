---
type: is
id: is-01m93pdnen9wr519s38dkjwgjs
title: Expose explicit Claude child results during cold catalog discovery
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-05T18:34:16.489Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8zrhqt5s777dp7hncqt2vag
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:10:51.475Z
updated_at: 2026-12-05T18:45:19.313Z
started_at: 2026-12-05T18:10:52.334Z
closed_at: 2026-12-05T18:45:19.313Z
close_reason: "Implemented and pushed on Agents overview #1091 at e69574381. Exact integrated focused tests, command-line goldens, and nested Codex and Claude Chrome passed. Hosted qualification continues in mb-0vpi and mb-ea6m."
resolution: null
duplicate_of: null
---
Direct Claude Conversation can render before catalog discovery. An explicit child result should identify its same-bundle source immediately, with a bounded safe lookup and warm/cold API parity; the reader should not need a reload or parent append.
