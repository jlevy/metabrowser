---
type: is
id: is-01mahwxgtv6krkqegcssncpgae
title: Migrate repo-pulse-panel.js and contributors-model.js to shared OutcomePolicy copy and Details
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
created_at: 2026-12-23T16:49:26.356Z
updated_at: 2026-12-23T17:09:30.666Z
started_at: 2026-12-23T17:09:30.666Z
---
builtin_plugins/folder/repo-pulse-panel.js and contributors-model.js check bogus NOTICE_FAILURE_OUTCOMES (failed, offline, timed_out, rate_limited), leak raw last_refresh.message into .notice boxes, and suppress notices when stale data exists. Delete duplicate local sets (NOTICE_FAILURE_OUTCOMES x2, AUTO_HOLD_OUTCOMES, REPO_METADATA_AUTO_HOLD, CONTRIBUTORS_AUTO_HOLD), consume the shared total OutcomePolicy, and route diagnostic detail to Details.
