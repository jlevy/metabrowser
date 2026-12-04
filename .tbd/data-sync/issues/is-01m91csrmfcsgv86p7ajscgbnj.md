---
type: is
id: is-01m91csrmfcsgv86p7ajscgbnj
title: Attribute the final CLI first-byte and interaction sampling hold
kind: bug
status: in_progress
priority: 1
version: 11
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47417570076/artifacts/15886431807
    at: 2026-12-04T20:44:14.556Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47425106420/artifacts/15887944746
    at: 2026-12-04T21:15:31.179Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47425750965/artifacts/15891840444
    at: 2026-12-04T21:15:31.183Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47426883223/artifacts/15891565703
    at: 2026-12-04T21:21:29.463Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47442286392
    at: 2026-12-04T23:05:59.556Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47442527152
    at: 2026-12-04T23:05:59.557Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47443168435/artifacts/15897159414
    at: 2026-12-04T23:05:59.557Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47443952084
    at: 2026-12-04T23:06:40.982Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T20:44:13.326Z
updated_at: 2026-12-04T23:06:40.983Z
started_at: 2026-12-04T20:44:14.151Z
---
Exp-152 has a registered release hold on TTFB pairs 2/3/6 and interaction p95 pairs 4/5. Hard gates and exact documented backend equivalence pass. Navigation timing places most first-byte increase inside server wall time while the rendering stack changed no server path. Prepare preregistered focused diagnosis to split shell metadata executor wait, inventory, assembly and interaction processing/frame timing without modifying release product or admission thresholds.

## Notes

Hosted diagnostic 47426883223 completed all 54 requests on exact exp-152 wheels and corpus. ZIP 15891565703, SHA256 ac9dc1fd7406ae86dd3657635385d8d30b68fa403bf6bb87fc2fc7e744cf71b0, all 33 members verified. First HTTP shell request across three pairs 26.8→25.3, 19.6→7.8, 8.8→14.3 ms. Shell provider read consistently 11 rows, under 0.21 ms CPU. One later candidate 136.2 ms client first byte had only 6.6 ms inside ASGI. Root navigation tally consumed ~64/157/297 ms CPU at rising scan coverage on either product; it occurs after the shell TTFB. Trace isolates HTTP phases but cannot reproduce browser concurrency or explain away the frozen release hold. Earlier Event Timing diagnosis observed processing ≤0.3 ms and presentation-frame attribution on an older candidate. Two retained preflight-only attempts launched no servers. Exact full verification 47417365733 passed.

User requested continuation with the same Astra investigator. Prepare a preregistered exact-wheel headed-browser attribution experiment using reversed release-candidate pairs and interleaved same-wheel control pairs. Reuse the prior exact Chromium endpoint replay and request-scoped server phases. Compare the same trusted gestures, record scan coverage, and isolate an intervention only if the staged evidence warrants it. Keep the existing release comparison and hold unchanged.

Native browser capability verified in run 47443168435, artifact 15897159414, ZIP SHA-256 a1959ea4fb65ea040045132588580aae173d961b2ca5d6af55044f1256b8bf14. Exact original Google Chrome stable version 158.0.8127.88, revision @0cefb18236a23db1ebb6b2bc040fbbaf8cbe759e, admitted 12 trusted clicks including four native events below observer threshold. Prior setup attempts 47442286392 and 47442527152 are retained; neither collected product observations. Full attribution remains separate from release qualification.
