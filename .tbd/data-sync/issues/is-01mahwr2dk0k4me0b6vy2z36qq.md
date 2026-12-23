---
type: is
id: is-01mahwr2dk0k4me0b6vy2z36qq
title: Deduplicate Pulls, Doctor, Pulse, and Contributors session goldens and add cross-surface error-contract matrix
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
hold: null
hold_until: null
review: null
created_at: 2026-12-23T16:46:27.762Z
updated_at: 2026-12-23T17:56:12.709Z
started_at: 2026-12-23T17:50:50.393Z
closed_at: 2026-12-23T17:56:12.709Z
close_reason: Implemented in Phase 1 Layer 3 (stack/err-p1-3-test-and-golden-cleanup)
resolution: null
duplicate_of: null
---
High-priority test and golden cleanups from general-testing-rules and golden-testing-guidelines:

- Replace the ~200-line repeated JSON failure dump in tests/golden/cli-ui-github-pulls-panel.tryscript.md with a compact 1-line-per-outcome table.
- Generalize tests/dom/github-setup-guidance-behavior.js into one cross-surface error-contract matrix covering all 6 surfaces (pulls-panel.js, pulls-page.js, pull-page.js, pull-files-tree.js, repo-pulse-panel.js, contributors-model.js) against real backend envelopes.
- Remove the ~400 lines of verbatim assert run_session(...) == {...} triple-duplication in tests/test_github_pulls_panel_session.py (and ~210 lines of mirrored golden output).
- Shard the 2,809-line tests/dom/github-pulls-panel-session.js by concern (paint, numbers, lifecycle/failures), eliminating the artificial --part 2 V8-regex split.
- Replace hand-crafted fake-outcome mocks and golden-mirror assertions in tests/test_repo_pulse_session.py and tests/test_contributors_session.py with real backend producer / Pydantic-validated envelopes plus focused semantic invariants (following tests/test_event_reports_session.py).
- Deduplicate tests/golden/cli-doctor.tryscript.md (~450 lines saved) by keeping one full text + one full JSON golden and slicing error variants with jq/grep, and trim static-prose restatements from tests/test_doctor.py.

## Notes

Narrowed scope after splitting Pulse/Contributors envelopes and Doctor golden dedup into dedicated beads: Pulls golden compact 1-line-per-outcome failure table (cli-ui-github-pulls-panel.tryscript.md), generalized cross-surface error-contract matrix (tests/dom/github-setup-guidance-behavior.js across pulls-panel.js, pulls-page.js, pull-page.js, pull-files-tree.js, repo-pulse-panel.js, contributors-model.js), removing ~400-line triple-duplication in test_github_pulls_panel_session.py, and sharding github-pulls-panel-session.js by concern (dropping --part 2 V8-regex split).
