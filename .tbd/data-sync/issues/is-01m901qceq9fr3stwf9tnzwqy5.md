---
type: is
id: is-01m901qceq9fr3stwf9tnzwqy5
title: Remove repeated plugin stylesheet probes from the browser shell
kind: task
status: closed
priority: 2
version: 10
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1070
    at: 2026-12-04T08:24:51.464Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47297800170
    at: 2026-12-04T08:30:48.544Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47297794663
    at: 2026-12-04T08:36:46.844Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T08:11:26.550Z
updated_at: 2026-12-04T09:09:38.000Z
started_at: 2026-12-04T08:11:38.246Z
closed_at: 2026-12-04T09:09:37.999Z
close_reason: "Reviewed, verified and merged in #1070"
resolution: null
duplicate_of: null
---
Measure the released browser shell on current main, avoid repeated plugin stylesheet filesystem probes by using the asset stamp, and verify that live and unstamped plugins still see stylesheet changes. This is diagnostic work separate from release qualification.

## Notes

Merged #1070 at b9b506d632982b32362d947819f15cc5cd624797. Exact reviewed head 742fa5701 passed ordinary CI 47297794663 and complete make verify 47297800170; prepare and verified tree hashes both equal 3586d5bb60a7ff39c4eb79be822a8679a72d9543. Both senior findings were fixed and independent Astra performance review confirmed 18 to 0 filesystem probes with identical output. Release candidate requires a new installed benchmark.
