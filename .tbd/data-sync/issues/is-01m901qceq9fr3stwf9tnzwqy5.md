---
type: is
id: is-01m901qceq9fr3stwf9tnzwqy5
title: Remove repeated plugin stylesheet probes from the browser shell
kind: task
status: in_progress
priority: 2
version: 8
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
created_at: 2026-12-04T08:11:26.550Z
updated_at: 2026-12-04T08:36:47.182Z
started_at: 2026-12-04T08:11:38.246Z
---
Measure the released browser shell on current main, avoid repeated plugin stylesheet filesystem probes by using the asset stamp, and verify that live and unstamped plugins still see stylesheet changes. This is diagnostic work separate from release qualification.

## Notes

PR #1070 head 742fa5701 has the senior review, both verified dispositions, and dedicated Astra performance review. Seven exp-148 pairs recorded 18 to 0 direct stylesheet probes and identical configuration. Focused suite passed 452 tests, Ruff and Python types passed. Exact-head CI 47297794663 passed. Hosted make verify 47297800170 is running on source tree 3586d5bb60a7ff39c4eb79be822a8679a72d9543, verified from its checksum-attested preparation artifact. PR remains draft pending the full gate. This does not clear the exp-147 release hold.
