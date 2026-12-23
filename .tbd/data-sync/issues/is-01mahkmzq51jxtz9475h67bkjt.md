---
type: is
id: is-01mahkmzq51jxtz9475h67bkjt
title: Map newer_cache, unknown_cache, and account_changed in shared GitHub refresh copy and align /pulls, Pulse, and Contributors
kind: bug
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T14:07:29.507Z
updated_at: 2026-12-23T17:33:29.005Z
started_at: 2026-12-23T17:09:30.613Z
closed_at: 2026-12-23T17:33:29.005Z
close_reason: Implemented in Phase 1 Layer 1 (stack/err-p1-1-outcome-policy-and-gates)
resolution: null
duplicate_of: null
---
Gap 1 from the 2026-12-23 Pulls newer_cache investigation.

- src/metabrowser/builtin_plugins/github/copy.js (REFRESH_FAILURES) omits newer_cache, unknown_cache, and account_changed, so pulls-panel.js, pull-page.js, and pull-files-tree.js all collapse them to generic "Could not refresh..." fallback text (pinned in tests/golden/cli-ui-github-pulls-panel.tryscript.md).
- Copy must satisfy docs/design-system-messages.md and tests/test_reader_messages.py (MECHANICS forbids "cache"/"cached" and "schema version"; follow pull-page.js existing "saved copy ... from another version" wording, e.g. "Saved GitHub data was written by a newer version of Metabrowser.").
- Add an exhaustiveness test asserting every backend PullDataState reachable from refresh paths has an explicit reader-copy entry (or is intentionally listed as generic like gh_failed).
- Align three inconsistent surfaces found on origin/main (aa8bd0726):
  1. src/metabrowser/builtin_plugins/github/pulls-page.js (/pulls wide-row page) currently drops model.operation, model.connection.text, and model.advisory completely.
  2. src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js and contributors-model.js check a mismatched NOTICE_FAILURE_OUTCOMES (failed, offline, timed_out, rate_limited) instead of GitHub real PullRefreshStamp.outcome codes, and leak raw last_refresh.message into .notice boxes instead of using shared fixed copy + Details.

## Notes

Updated per 2026-12-23 rigor review: narrow PullRefreshStamp.outcome to a closed Literal[...] (lenient only on historical on-disk read), replace refreshFailureText + the 4 ad hoc JS sets (NOTICE_FAILURE_OUTCOMES x2, AUTO_HOLD_OUTCOMES, REPO_METADATA_AUTO_HOLD, CONTRIBUTORS_AUTO_HOLD) with one total Record<RefreshFailureOutcome, OutcomePolicy> ({text, autoPause, action, offerDetails}, zero optionals), add Python<->JS outcome parity gate, add AST ban on last_refresh.message in reader-message-literals.mjs / test_reader_messages.py (with planted probe), and make test_notice_style.py scan builtin_plugins/**/*.css and auto-discover .notice use sites.
