---
type: is
id: is-01m8wd8s1yd4pde800sf82mzmc
title: Eliminate the stale ellipsis for stack child loading in navigation
kind: bug
status: in_progress
priority: 1
version: 5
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
review: pending
review_changed_at: 2026-12-02T22:44:50.647Z
created_at: 2026-12-02T22:16:13.112Z
updated_at: 2026-12-02T22:44:50.647Z
started_at: 2026-12-02T22:35:10.144Z
---
A live native window shows an ellipsis under a stack for minutes. Trace the stack member/file comparison state and which renderer draws the placeholder. Use the shared delayed progress indicator while work is running, with a typed retryable terminal state when the operation cannot proceed. Verify the live case independently of the earlier admission fix.

## Notes

Implemented and published in draft PR https://github.com/jlevy/metabrowser/pull/1023, exact head 8f9add3761b1fffad8cd1928befe181e9ab0ea9e. Summary reads in the production Pulls controller now combine the existing visible-metadata deadline with their local cancellation signal. A timeout settles the read and releases the serial lane; held totals, active progress nodes, disposal, and retry backoff retain their existing behavior.

Deterministic before/after: copied the new production-controller stack and row sessions into an archive of preceding HEAD 01fcc618e. Both exit 1 against that preceding controller with the missing summary-deadline assertions. Both exit 0 against the patched controller: the stalled stack placeholder clears, the next stack displays its total, all four stalled row placeholders clear, no immediate retry occurs, and local disposal is distinct from timeout. This proves the separate stalled-transport regression, not the cause of every historical ellipsis observation.

Validation: full lint-check passed using the already installed locked environment; 26 focused route, DOM, design and Chrome tests passed (8 Chrome starts, 0 failed); three browserless golden transcripts passed all 10 blocks. Hosted CI and independent final review remain pending. Preserve the draft and land after PR #1017. No production restart was performed for publication.
