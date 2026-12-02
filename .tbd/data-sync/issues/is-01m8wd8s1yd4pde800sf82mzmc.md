---
type: is
id: is-01m8wd8s1yd4pde800sf82mzmc
title: Eliminate the stale ellipsis for stack child loading in navigation
kind: bug
status: closed
priority: 1
version: 7
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1023
    at: 2026-12-02T22:44:47.762Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8svjahx4e3j48a5kh608ett
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-02T23:16:58.355Z
created_at: 2026-12-02T22:16:13.112Z
updated_at: 2026-12-02T23:16:58.355Z
started_at: 2026-12-02T22:35:10.144Z
closed_at: 2026-12-02T23:16:58.355Z
close_reason: null
resolution: null
duplicate_of: null
---
A live native window shows an ellipsis under a stack for minutes. Trace the stack member/file comparison state and which renderer draws the placeholder. Use the shared delayed progress indicator while work is running, with a typed retryable terminal state when the operation cannot proceed. Verify the live case independently of the earlier admission fix.

## Notes

Implemented and published in draft PR https://github.com/jlevy/metabrowser/pull/1023, exact head 8f9add3761b1fffad8cd1928befe181e9ab0ea9e. Summary reads in the production Pulls controller now combine the existing visible-metadata deadline with their local cancellation signal. A timeout settles the read and releases the serial lane; held totals, active progress nodes, disposal, and retry backoff retain their existing behavior.

Deterministic before/after: copied the new production-controller stack and row sessions into an archive of preceding HEAD 01fcc618e. Both exit 1 against that preceding controller with the missing summary-deadline assertions. Both exit 0 against the patched controller: the stalled stack placeholder clears, the next stack displays its total, all four stalled row placeholders clear, no immediate retry occurs, and local disposal is distinct from timeout. This proves the separate stalled-transport regression, not the cause of every historical ellipsis observation.

Validation: full lint-check passed using the already installed locked environment; 26 focused route, DOM, design and Chrome tests passed (8 Chrome starts, 0 failed); three browserless golden transcripts passed all 10 blocks. Hosted CI and independent final review remain pending. Preserve the draft and land after PR #1017. No production restart was performed for publication.

Review follow-up: commit 30201e17df5e7fea1b68fbef4d59240c3dd3ac86 on PR #1023 fixes the confirmed stalled refresh acknowledgement and failed-row Retry paths. Retry retains the failed operation, including when a late acknowledgement arrives; only a pending member admission can synthesize an admission failure. Stack GETs have owner cancellation plus a child metadata deadline. A sent POST uses its own deadline, so closing stops only unsent asks; a lost acknowledgement retains the observation grace for a possibly admitted job. Comparison downloads keep the original owner signal and no metadata deadline.

The immediate-Retry, late-acknowledgement, and missing-deadline assertions failed before their fixes and pass now. The production session also confirms later idle reads settle to Retry, server-admitted work remains observable, closing cancels a comparison download, and a slow comparison outlives metadata deadlines. Validation at this revision: 19 focused tests, 12 golden blocks, all three browser type configurations, exact formatting, and full lint-check passed. The preceding pushed head passed hosted CI; new-head CI and final independent review remain pending. No merge or deployment performed.
