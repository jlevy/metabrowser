---
type: is
id: is-01m8z33a5vqkj11nj61d6wnq1a
title: Implement the native single-file Tail preview
kind: task
status: in_progress
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1063
    at: 2026-12-04T00:03:42.835Z
delegate: codex@spud10
labels:
  - streaming
dependencies:
  - type: blocks
    target: is-01m8zmrsqdk47d98wdh2qathha
  - type: blocks
    target: is-01m8zmrt6mf8hndzkyt5tjkxqx
parent_id: is-01m8yr5y03y83gazsrm0gcrmjr
hold: null
hold_until: null
review: null
created_at: 2026-12-03T23:16:11.578Z
updated_at: 2026-12-04T04:25:01.907Z
started_at: 2026-12-03T23:16:12.273Z
closed_at: null
close_reason: null
resolution: null
duplicate_of: null
---
Mount Tail for an uncompressed text or JSONL file inside Metabrowser. Page recent records and resume through the shared watcher. Verify the first slice through the browser, CLI and focused tests.

## Notes

PR #1063 on codex/native-log-tail adds the initial single-file native Tail view. The Codex and Claude fixture preview and focused tests passed. Draft stack 1064 awaits full CI.
