---
type: is
id: is-01m8zp9793zgn1wj88fvgajh5t
title: "PR #1068 A2: preserve the raw paired JSON as immutable text evidence"
kind: bug
status: closed
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1068
    at: 2026-12-04T04:51:29.808Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/b1dd60bddb4372701800d5d777301b8b78828406
    at: 2026-12-04T05:33:51.934Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T04:51:28.162Z
updated_at: 2026-12-04T05:33:52.293Z
started_at: 2026-12-04T04:51:29.145Z
closed_at: 2026-12-04T05:33:52.293Z
close_reason: "Reviewed byte-preserving evidence retention landed in verified PR #1068"
resolution: null
duplicate_of: null
---
Biome rejects the archived Python-formatted raw JSON. Preserve its exact artifact bytes and fix the evidence representation and links without changing the result.
