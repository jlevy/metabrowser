---
type: is
id: is-01m912gk44qp16qky6qe4nhseh
title: Qualify the inventory lease improvement in the installed CLI comparison
kind: task
status: closed
priority: 1
version: 9
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/21704e2f5940112514d99f1204198eaf2559e2d2
    at: 2026-12-04T17:52:35.550Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47391479144
    at: 2026-12-04T17:52:35.551Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47391392941
    at: 2026-12-04T18:18:22.446Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47388836185/artifacts/15871388712
    at: 2026-12-04T18:18:22.448Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47391479144/artifacts/15873456325
    at: 2026-12-04T18:21:52.773Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1079
    at: 2026-12-04T18:29:12.890Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T17:44:27.012Z
updated_at: 2026-12-04T18:49:07.913Z
started_at: 2026-12-04T17:44:34.740Z
closed_at: 2026-12-04T18:49:07.912Z
close_reason: "Exp-150 completed and immutable evidence archive merged in reviewed #1079 at 5c450ac35. Backend gates cleared; browser CSS hard limit and repeated first byte remain on the release hold in mb-ezgg and mb-nqy0."
resolution: null
duplicate_of: null
---
Register and run exactly one new installed comparison against published CLI 0.16.0 after the #1078 runtime optimization lands. Preserve all release performance and raw equivalence gates, certify file-age stability before backend runs, and independently review the driver. Retain protocol, exact wheel identity, raw artifact hashes and results. Previous exp-149 hold remains part of the record.

## Notes

Started one exp-150 qualification against prior published 0.16.0, frozen source c28b4a061aedfe261b8632843956265df4a4bf74 and tree c1ece97a6ff556d1682f7f64dd35c9863655d0b0. Driver 21704e2f5940112514d99f1204198eaf2559e2d2, protocol SHA-256 9261fe33141044e575ff561c1760e745449454ab251ac01b1fadb78f32f614b0. Independent prelaunch review resolved process-group cleanup and preserved quiet-load admission after preflight. PyPI non-yanked control metadata and expected digest checked independently. Preserve all hard and relative limits and equivalence fields. If an isolated backend crossing lacks its registered retry because stock equivalence refused intentional metadata, record uncertainty rather than accept it. Exact main CI 47391392941 and hosted make verify 47388836185 are running in parallel.

Exact merged main CI 47391392941 and full make verify 47388836185 are green. Full gate ZIP artifact 15871388712 SHA-256 b18d400cbb419b46246aa427295f52c983c5c18a0854b6637ccb3acd8a36b7b3 and each hashed member verified. The tested and verified trees both equal c1ece97a6ff556d1682f7f64dd35c9863655d0b0, the exact candidate merge tree. No release was tagged pending the installed performance outcome.
