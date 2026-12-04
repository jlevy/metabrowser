---
type: is
id: is-01m906m4reqxnkkzg17r956gcz
title: Fix checkout-store readiness polling on transient ref changes
kind: bug
status: closed
priority: 1
version: 6
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47307422194/job/144954013753
    at: 2026-12-04T09:37:46.920Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1072
    at: 2026-12-04T09:45:55.503Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47318987045
    at: 2026-12-04T11:00:11.376Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T09:37:03.235Z
updated_at: 2026-12-04T11:00:12.145Z
started_at: 2026-12-04T09:37:46.523Z
closed_at: 2026-12-04T11:00:12.144Z
close_reason: "Merged in #1072; exact source passed PR CI and main push CI 47318987045."
resolution: null
duplicate_of: null
---
Main CI 47307422194 admitted Git 2.43.7 shard 2 returned documented 503 source_refs_moved during _ready polling of a background origin refresh. Keep exact successful-ref assertions and tolerate only the typed transient outcome in the bounded readiness helper. Verify and merge through the red-main gate.
