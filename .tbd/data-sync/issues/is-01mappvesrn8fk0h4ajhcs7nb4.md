---
type: is
id: is-01mappvesrn8fk0h4ajhcs7nb4
title: Fix /pulls status bar margin, remove fake breathing skeletons on newer_cache/failure states, and add Reset saved data action to Overview/Pulse/Activity/Contributors notices
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T13:39:39.447Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-25T13:41:00.489Z
closed_at: 2026-12-25T16:38:59.433Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1231
resolution: null
duplicate_of: null
---
Immediate UI fixes when saved GitHub data hits newer_cache / unknown_cache / failed states: align .github-pulls-page-status and /pulls advisory with content gutter (--content-padding-x + --reading-inset), stop pulls-panel listStatus/pulls-page from marking failed/paused envelopes as pending skeletons, avoid printing 'No pull requests match this filter.' below an error banner, and wire Reset saved data (POST /api/plugin/github/cache-clear) on Overview, Pulse, Activity, and Contributors notices.

## Notes

PR #1231 (Stack #1230 layer 3/3, branch stack/ui-p3-cache-notice-layout-and-skeletons, commit 4619be856). Verified locally: make format, ruff, biome, tsc (strict + legacy), check_startup_scripts (222,765 B), changelog check, test_reader_messages + test_design_vocabulary (154/154), and 6 tryscript goldens (3 updated for actionKind: retry). Remaining for next agent: run full Chrome tests (test_repo_pulse_chrome, test_pulse_chrome, test_activity_chrome, test_contributors_chrome, test_github_pulls_*), review/confirm CI on Stack #1230 (#1228/#1229/#1231), merge when green, and close mb-svt7, mb-1wly, mb-qh1j.
