---
type: is
id: is-01m91bqyyy2p8k4kzq7w913y4j
title: Qualify the exact CLI runtime with the final rendered-comparison changes
kind: task
status: in_progress
priority: 1
version: 7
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
updated_at: 2026-12-05T00:28:14.350Z
started_at: 2026-12-04T20:25:46.640Z
---
Frozen exp-152 compares reviewed source 9a462dbf8d2407302185bd78c51c0beaaee5361c, tree 2548ea6de7f23b32aab96929f129cc94f979de7a, with published 0.16.0 after the final in-scope visual changes. The exact workflow and thresholds reuse exp-151. Retain all results and accept only the known registry fingerprint/revision and intentional configurable inventory cap differences if all other tallies and all responsiveness gates pass.

## Notes

Reviewed exp-152 evidence and absolute verification landed through #1097, runtime unchanged. The exact red-main-tested merge tree landed as b4f4eb553f. Exp-152 release hold remains unresolved in three first-byte and two interaction-p95 pairs. Exact full verification was green and active-walk HTTP attribution found shared inventory cost and scheduling variability without identifying a product cause. No tag or PyPI publication.
