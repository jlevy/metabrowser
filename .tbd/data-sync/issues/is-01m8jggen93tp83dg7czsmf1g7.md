---
type: is
id: is-01m8jggen93tp83dg7czsmf1g7
title: Run hosted complete make verify for the exact CLI 0.14 release preparation source
kind: task
status: in_progress
priority: 1
version: 5
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46214082031
    at: 2026-11-29T02:07:07.347Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T02:00:26.020Z
updated_at: 2026-11-29T02:43:06.457Z
started_at: 2026-11-29T02:00:53.145Z
---
Run the known hosted complete make verify job against exact corrected CLI release preparation source 47fbd95262722ac969ddede053fb6264adba3973. Preserve the independent verification-only branch and explicit source checkout; no main or root-checkout changes, existing diagnostic-branch mutation, PR, merge, tag, release, or publication. Report the exact run, attempt, and complete result including distribution and installed-wheel smoke validation.

## Notes

The exact tested source is 47fbd95262722ac969ddede053fb6264adba3973. The isolated workflow head is 4d830adfb506def56b0d1646fc4b056d208bac99 on codex/cli-014-exact-verify-4ee15b1. Hosted run 46214082031 has only the retained verify job, cloned unchanged from 7e7cda99c; the comparison job and unused control input were removed. Checkout is pinned explicitly to the source SHA. Read-only token permissions and all reviewed action/tool pins remain unchanged. Shipping/tooling code and dependency locks match the previous verified runtime 62340bb757119ca3dbcd98cba552dc4aa174f7c9.

Attempt 1, verify job 141194058517, failed only tests/test_github_pulls_stacks_chrome.py::test_the_pulls_stack_groups_share_the_stack_menus_design_in_chrome. The error was: #106 disclosure did not settle; last keyboard state ["#105", null, 0], from tests/dom/github-pulls-stacks-chrome.mjs:1158. Unit tier: 11209 passed, 72 legitimate skips, 1 xfailed. Serial tier: 78 passed, 1 legitimate skip. Chrome tier: 92 passed and 1 failed; 89 Chrome starts had zero start failures. The required later golden/audit/distribution stages were not reached. The full log independently confirms checkout of the exact 47fbd9526 source. Lean String.raw annotations are warnings, not the gate failure.

The coordinator explicitly requested one failed-job rerun at the same exact source while a separate owner investigates the keyboard-disclosure root cause. Attempt 2 is now in progress, with verify job 141202926694. No source or workflow file was changed for this rerun. The complete gate, including distribution and installed-wheel smoke checks, remains pending.

The earlier ac917ef source was superseded before launch. Superseded source 4ee15b1 had run 46213901630 fail on an experiment-record hygiene issue, then the coordinator corrected prose and removed the private URL. Only CANDIDATE_SHA changed in the isolated workflow when retargeting to 47fbd9526. Both pushes preserved the existing diagnostic branch head. Normal pre-commit ran; YAML parse/job-identity assertions and git diff checks passed. The prior scoped test-only exception excluded only the named redundant local pre-push quality command. No main change, root-checkout mutation, PR, merge, tag, release, or publication was performed.
