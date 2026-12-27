---
type: is
id: is-01m96fgvjmkpsbayjb6cd2tx7c
title: Do not run ci-ok on cancelled workflow runs to eliminate phantom PR failures
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/archive/plan-2026-11-16-fast-ci.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
hold: null
hold_until: null
review: null
created_at: 2026-12-06T20:07:59.312Z
updated_at: 2026-12-27T15:54:46.092Z
started_at: 2026-12-06T20:09:27.545Z
closed_at: 2026-12-06T20:27:30.411Z
close_reason: "Merged PR #1109 (head daefb8615, Review A approved, CI 47696801803 green across all 20 jobs including skipped stack-integration)."
resolution: null
duplicate_of: null
---
ci-ok uses if: always() in .github/workflows/ci.yml, so when cancel-in-progress cancels a duplicate/superseded pull_request run on the same head_sha (common on gh stacks), ci-ok still runs, sees all upstream jobs cancelled, exits 1 (FAILURE), delays the replacement run by ~1 minute, and leaves a phantom red ci-ok: FAILURE in statusCheckRollup alongside the passing run's ci-ok: SUCCESS. Switch ci-ok to if: ${{ !cancelled() }} (or if: ${{ always() && !cancelled() }} if needed for skipped upstream jobs), update devtools/check_ci.py, tests/test_check_ci.py, and docs, and verify live on GitHub Actions that (1) ci-ok still runs when upstream jobs fail or are legitimately skipped, and (2) cancelled runs do not emit ci-ok: FAILURE.

## Notes

Opened PR #1109 at head daefb8615007b4565d954c4e54fcf7c39cc92e36; running Review A and live GitHub Actions verification.
