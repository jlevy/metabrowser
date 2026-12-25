---
type: is
id: is-01mandm11d65zrhxmh66p7tw4y
title: Harden SoftSchema pinned_index closed-scope retry and cross-thread loop close
kind: task
status: open
priority: 3
version: 2
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
created_at: 2026-12-25T01:39:04.365Z
updated_at: 2026-12-25T01:51:43.487Z
---
Optional non-blocking suggestions 1 & 2 from PR #940 Review L (https://github.com/jlevy/metabrowser/pull/940#pullrequestreview-6502934294): guard open_pinned() retry with 'not current_cache_use_scope().closed' and wrap cross-thread call_soon_threadsafe in contextlib.suppress(RuntimeError) in src/metabrowser/builtin_plugins/softschema/pinned_index.py.
