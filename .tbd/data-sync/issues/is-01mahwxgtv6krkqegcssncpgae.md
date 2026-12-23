---
type: is
id: is-01mahwxgtv6krkqegcssncpgae
title: Migrate repo-pulse-panel.js and contributors-model.js to shared OutcomePolicy copy and Details
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
created_at: 2026-12-23T16:49:26.356Z
updated_at: 2026-12-23T16:49:26.356Z
---
builtin_plugins/folder/repo-pulse-panel.js and contributors-model.js check bogus NOTICE_FAILURE_OUTCOMES (failed, offline, timed_out, rate_limited), leak raw last_refresh.message into .notice boxes, and suppress notices when stale data exists. Delete duplicate local sets (NOTICE_FAILURE_OUTCOMES x2, AUTO_HOLD_OUTCOMES, REPO_METADATA_AUTO_HOLD, CONTRIBUTORS_AUTO_HOLD), consume the shared total OutcomePolicy, and route diagnostic detail to Details.
