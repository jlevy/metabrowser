---
type: is
id: is-01m91bqyyy2p8k4kzq7w913y4j
title: Qualify the exact CLI runtime with the final rendered-comparison changes
kind: task
status: in_progress
priority: 1
version: 10
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47417570076
    at: 2026-12-04T20:25:47.021Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47417365733
    at: 2026-12-04T20:25:47.022Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1097
    at: 2026-12-04T20:52:58.949Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47429613156
    at: 2026-12-04T22:33:36.962Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47426883223/artifacts/15891565703
    at: 2026-12-04T22:33:36.963Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1098
    at: 2026-12-05T00:28:14.349Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T20:25:45.694Z
updated_at: 2026-12-05T03:44:04.207Z
started_at: 2026-12-04T20:25:46.640Z
---
Frozen exp-152 compares reviewed source 9a462dbf8d2407302185bd78c51c0beaaee5361c, tree 2548ea6de7f23b32aab96929f129cc94f979de7a, with published 0.16.0 after the final in-scope visual changes. The exact workflow and thresholds reuse exp-151. Retain all results and accept only the known registry fingerprint/revision and intentional configurable inventory cap differences if all other tallies and all responsiveness gates pass.

## Notes

Reviewed exp-152 evidence and absolute verification landed through #1097, runtime unchanged. The exact red-main-tested merge tree landed as b4f4eb553f. Exp-152 release hold remains unresolved in three first-byte and two interaction-p95 pairs. Exact full verification was green and active-walk HTTP attribution found shared inventory cost and scheduling variability without identifying a product cause. No tag or PyPI publication.

For user final review, detached main 49b0b47c0d0f731591f7716def6d434553210395 produced unpublished 0.17.0.dev330 CLI wheel (sha256 4c68c67d0db6e52c288bc796152cec43bec9a35cd15355132bb2ecc0d484a9f0) and source package (sha256 3c3b6ed807b20cecf5ff0712cb245772aa4b8daecfda437aad3b851b8ed263bd). Package inspection and isolated install smokes passed. Pinned Node 24.18.0 and skills 1.5.20 installed the source-exported skill into a temporary project and matched its bytes. Staged files and logs are under .bench/cli-0170-final-user-review. Main CI 47458942283 passed. Statistical qualification pending. User retains final release cutting/publication approval.

Read-only publication preflight at exact main verified no uv index-source overrides, no stale manual version pins, and the assembled CLI changelog with an empty fragment queue. Repository pypi environment exists and the pinned workflow uses trusted publishing. Standalone CLI review notes with working source links are at .bench/cli-0170-final-user-review/cli-0.17.0-notes-for-review.md. Both proposed release tags remain absent. No publication implied.

The isolated installed CLI also fetched current public PR 1058 using the real GitHub CLI, returned its exact head and green check rollup, listed all seven changed paths from its comparison route, and returned the changed installation guide in Full view with 75 rendered blocks. The standalone sanitized evidence is .bench/cli-0170-final-user-review/cli-live-github-review.log SHA-256 1f3f8193175adc7cfb03ccb3c53618c321303e19acd164e644e71aaa1744e7f0.
