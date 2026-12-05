---
type: is
id: is-01m91dvhgy6hqsfxbwc43nrg2x
title: Investigate local checkout-fixture timeouts in make verify
kind: bug
status: in_progress
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47423336736
    title: Final hosted comparison run
    at: 2026-12-04T21:04:22.103Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555967577
    title: Hosted verification of the same product tree
    at: 2026-12-05T19:14:35.706Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47557491427
    title: Exact final integration passed all 20 hosted checks
    at: 2026-12-05T19:31:13.774Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
created_at: 2026-12-04T21:02:40.157Z
updated_at: 2026-12-05T19:31:13.775Z
started_at: 2026-12-04T21:03:59.636Z
---
On the authorized external test volume, checkout CLI fixtures exceeded the 55-second per-test cap during both full local parallel runs. The six-worker retry passed 4,415 cases before pytest-xdist failed while replacing crashed workers. Agents-focused checks pass. Keep the local infrastructure failure tracked separately from the hosted qualification of the Agents stack.

## Notes

All three timeout cases passed in an isolated rerun in 40.37 seconds. The separate checkout case from the first suite also passed all three parameterizations in isolation. The full six-worker run lost checkout workers at the 55-second test cutoff, then pytest-xdist raised KeyError while rescheduling the replacement workers. No checkout production source was changed by the Agents PR.
The cc7b96cf7 chart follow-up reproduced the same local parallel checkout timeout with three workers, including tests/test_checkout_revisions.py::test_raw_answers_as_a_pin_when_the_revision_arrived_after_the_request, inside the checkout fixture. Focused Chrome, design and browserless tests passed. The full local verify invocation cannot pass after the worker exits.

The external macOS full parallel run at e69574381 reported 11,687 passing tests and four local fixture failures: an undecodable-gh subprocess timeout, two Github checkout goldens missing preflight stub calls, and a worker timeout in the checkout fixture. Isolated reruns on the final product tree passed both transient-output variants, both golden cases, and the checkout fixture. The same product tree passed all 20 hosted integration checks. Keep this bead open for the parallel local test harness.

The second external macOS parallel run on the final product tree completed with 11,692 tests passing and four failures in GitHub checkout metadata, cache-child lease release, the transient-output process probe, and the GitHub pull-list golden. All four passed in isolated reruns, including the two new cases on the exact final draft 22655e46ad. Hosted qualification passed at every stack head (final integration 47557491427). Keep the local aggregate issue open.
