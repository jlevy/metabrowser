---
type: is
id: is-01mapqk9k1b4sm2axejd7c5jxj
title: "Online performance and offline graceful handling: two-plane connectivity, Refresh status indicator, and fault-injection harness"
kind: epic
status: in_progress
priority: 1
version: 26
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1232
    at: 2026-12-25T13:57:18.940Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1238
    at: 2026-12-26T10:40:05.568Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1240
    at: 2026-12-26T10:40:05.569Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1241
    at: 2026-12-26T10:40:05.569Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1242
    at: 2026-12-26T10:40:05.569Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1243
    at: 2026-12-26T10:40:05.569Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1244
    at: 2026-12-26T10:40:05.569Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/stacks/1245
    title: "GitHub Stack #1245"
    at: 2026-12-26T10:40:05.926Z
labels:
  - Improvement
  - linear
dependencies: []
child_order_hints:
  - is-01mapqkzjzr3pmxvez31cka96q
  - is-01mapqm04jpeffx16svs2jkqkh
  - is-01mapqm0pvrvd8nfce5rqyveey
  - is-01mapqm184e41mhntvvhwejk3h
  - is-01mapqm1sq5k34ktgfvbg0setr
  - is-01mapqm2bqmxq1t3427jymc6zs
  - is-01mapqm2x2eb9hh87xxhy3rj4p
  - is-01mapqpyjn1xp81c4wkverxnzc
  - is-01maqc3xqrwqtj14xqc006tezw
  - is-01mas8ncqsnx3sep1pegmcahy7
  - is-01mas92tvmajkvqyqjbg1exmx7
  - is-01mas92wmg3fa7e97q5dfr0z5h
  - is-01mas97cgwgdnq9yx5k50ntnhe
  - is-01mas9x7najhncygtr2pvyyye3
  - is-01masj6h00wnyez5g04tpcw5x2
  - is-01masjhzbzf5zeygpcjn4jhzdt
  - is-01masjhztjrcrw39szhgf8tcg3
created_at: 2026-12-25T13:52:40.544Z
updated_at: 2026-12-26T16:22:18.194Z
extensions:
  linear:
    id: 717bbd0e-6067-4953-a622-52b0492e8cc6
    linked_at: 2026-12-25T13:56:35.015Z
---
End-to-end effort to make Metabrowser aggressively fast and current online while degrading gracefully across offline, low-bandwidth, flaky-API, blackholed-network, and sleep/wake scenarios (including full cloud-mirror offline usability), with a green/yellow/offline Refresh button indicator + hover details and a lightweight fault-injection simulation harness. Anchored by docs/project/reviews/review-2026-12-25-offline-online-graceful-handling.md (reconciled at a7c9323e7).

## Notes

Implemented end-to-end in formal GitHub Stack #1245 (https://github.com/jlevy/metabrowser/stacks/1245) on origin/main (05df6ab6b): #1232 (review), #1238 (plan + docs + fault harness), #1240 (Blocker/High fixes), #1241 (ConnectivityCoordinator + SSE watchdog), #1242 (/api/health + Cloud Status MenuMeters popover + Two-Tier Error UX), #1243 (split budgets + priority NetworkSlots + ETags + atomic timeline + offline keeps), #1244 (macOS NWPathMonitor/wake + mirror restore + CLI continuity + stack-review guide). All 7 PRs CI-green (ci-ok) and guided reviews verified ready; left open for human review.
