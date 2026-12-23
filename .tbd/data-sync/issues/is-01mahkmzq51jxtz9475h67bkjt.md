---
type: is
id: is-01mahkmzq51jxtz9475h67bkjt
title: Map newer_cache, unknown_cache, and account_changed in shared GitHub refresh copy and align /pulls, Pulse, and Contributors
kind: bug
status: open
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
created_at: 2026-12-23T14:07:29.507Z
updated_at: 2026-12-23T14:18:04.698Z
---
Gap 1 from the 2026-12-23 Pulls newer_cache investigation.

- src/metabrowser/builtin_plugins/github/copy.js (REFRESH_FAILURES) omits newer_cache, unknown_cache, and account_changed, so pulls-panel.js, pull-page.js, and pull-files-tree.js all collapse them to generic "Could not refresh..." fallback text (pinned in tests/golden/cli-ui-github-pulls-panel.tryscript.md).
- Copy must satisfy docs/design-system-messages.md and tests/test_reader_messages.py (MECHANICS forbids "cache"/"cached" and "schema version"; follow pull-page.js existing "saved copy ... from another version" wording, e.g. "Saved GitHub data was written by a newer version of Metabrowser.").
- Add an exhaustiveness test asserting every backend PullDataState reachable from refresh paths has an explicit reader-copy entry (or is intentionally listed as generic like gh_failed).
- Align three inconsistent surfaces found on origin/main (aa8bd0726):
  1. src/metabrowser/builtin_plugins/github/pulls-page.js (/pulls wide-row page) currently drops model.operation, model.connection.text, and model.advisory completely.
  2. src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js and contributors-model.js check a mismatched NOTICE_FAILURE_OUTCOMES (failed, offline, timed_out, rate_limited) instead of GitHub real PullRefreshStamp.outcome codes, and leak raw last_refresh.message into .notice boxes instead of using shared fixed copy + Details.
