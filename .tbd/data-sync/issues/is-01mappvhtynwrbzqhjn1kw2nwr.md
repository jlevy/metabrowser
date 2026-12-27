---
type: is
id: is-01mappvhtynwrbzqhjn1kw2nwr
title: Specify cache format mismatch, version-scoped cache isolation, and seamless automatic refetch workflows
kind: task
status: closed
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
child_order_hints:
  - is-01mapwy86vey1h01vmqcnrehgn
hold: null
hold_until: null
created_at: 2026-12-25T13:39:42.556Z
updated_at: 2026-12-27T15:41:45.370Z
started_at: 2026-12-25T14:19:17.713Z
closed_at: 2026-12-26T01:06:53.641Z
close_reason: Merged in https://github.com/jlevy/metabrowser/pull/1236
resolution: null
duplicate_of: null
---
Write a systematic spec covering pull_catalog.sqlite, repo_metadata, pull_record, layout.yml, and checkout_store: evaluate schema-versioned cache namespaces (so concurrent dev/app builds never collide or ping-pong rebuild) and seamless automatic refetch for disposable invalid caches instead of manual Reset saved data dead-end notices.

## Notes

Scope: pull_catalog.sqlite (src/metabrowser/builtin_plugins/github/pull_catalog.py), repo_metadata.py, pull_record.py, repository_snapshot.py, checkout_store.py, and cache/layout.py. User preference: invalid/mismatched disposable cache data should seamlessly refetch automatically rather than showing dead-end notices or fake breathing loading boxes. Must avoid ping-pong rebuilds when concurrent dev/app builds share a cache dir (evaluate schema-versioned cache namespaces or per-version SQLite files).
