---
type: is
id: is-01m8zf9ezhpffbfqbya747g6rx
title: "PR #1066 (merge): Refresh origin refs when entering revision lists"
kind: task
status: in_progress
priority: 1
version: 8
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T02:49:17.347Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47249882240
    at: 2026-12-04T02:49:17.347Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182359334
    at: 2026-12-04T02:58:13.614Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182399845
    at: 2026-12-04T02:58:13.615Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47235013476
    at: 2026-12-04T02:58:13.615Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1067
    at: 2026-12-04T03:16:15.256Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47257640270
    at: 2026-12-04T03:16:15.257Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182924450
    at: 2026-12-04T03:55:48.687Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47262304257
    at: 2026-12-04T03:55:48.688Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47262261492
    at: 2026-12-04T03:55:48.688Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z21dggyxv1pfh3x1n1vwr2
hold: null
hold_until: null
created_at: 2026-12-04T02:49:16.016Z
updated_at: 2026-12-04T03:55:49.044Z
started_at: 2026-12-04T02:49:16.663Z
---
Follow the complete tbd review and merge workflow at the pinned PR head. Verify all findings, dedicated review coverage, live main and PR CI, and direct merge after the locked dependency audit is green.

## Notes

DOMPurify dependency remediation is merged as #1067 at 966b2f4ee4bb3a49e19ce1c7d3e135160b540321; mb-eb0l closed. PR #1066 updated from that exact main to aa4e7724c5d444f6f097fef24429a1ad74f1a06d. The merge tree matches bb187a5d0fe50cfb6980d75890aad96c4333d7c2. Full make verify passed in 47257640270; artifact 15807540926 SHA-256 261d09bece1009fcff0b3fe926d078f418ba65861b09e393db8495bb3b453c52 was independently verified and names the exact tested and verified tree.

The initial senior and correctness reviews, B1/B2 dispositions, all subsequent reviews, and the additional Astra follow-up H were checked. H at https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182924450 confirms the unchanged ten feature commits, no resolution edits in the upstream merge, and the same stable observation and fetch coalescing construction. Both production Node replays passed. All seven guided steps and 21 anchors are ready at the new head.

Normal exact-head CI 47262304257 and newest main push CI 47262261492 still gate the direct merge.
