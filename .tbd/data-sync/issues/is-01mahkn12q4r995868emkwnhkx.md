---
type: is
id: is-01mahkn12q4r995868emkwnhkx
title: Pause Pulls tab background refresh polling on newer_cache, unknown_cache, and cache_unwritable
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
review: null
created_at: 2026-12-23T14:07:30.902Z
updated_at: 2026-12-23T17:33:29.013Z
started_at: 2026-12-23T17:09:30.641Z
closed_at: 2026-12-23T17:33:29.013Z
close_reason: Implemented in Phase 1 Layer 1 (stack/err-p1-1-outcome-policy-and-gates)
resolution: null
duplicate_of: null
---
Gap 3 from the 2026-12-23 Pulls newer_cache investigation.

- WATCH_PAUSED in src/metabrowser/builtin_plugins/github/pulls-panel.js only pauses on gh_missing, gh_too_old, not_logged_in, and not_found_or_private (unlike contributors-model.js and plugin-sdk-views.js, which already include newer_cache, unknown_cache, and cache_unwritable in AUTO_HOLD).
- On a newer_cache failure, pulls-panel.js keeps retrying every 60s indefinitely (observed 131 consecutive failed jobs in the live server event log) and displays a Retry button that can never succeed.
- Add newer_cache, unknown_cache, and cache_unwritable (or non-transient catalog refusals) to WATCH_PAUSED and update tests/dom/github-pulls-panel-session.js and tests/golden/cli-ui-github-pulls-panel.tryscript.md.

## Notes

Updated per 2026-12-23 rigor review: derive WATCH_PAUSED directly from the single-source total OutcomePolicy.autoPause (mb-1b8i) instead of maintaining a separate local Set.
