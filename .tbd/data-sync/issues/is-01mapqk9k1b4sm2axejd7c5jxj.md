---
type: is
id: is-01mapqk9k1b4sm2axejd7c5jxj
title: "Online performance and offline graceful handling: two-plane connectivity, Refresh status indicator, and fault-injection harness"
kind: epic
status: in_progress
priority: 1
version: 15
spec_path: docs/project/specs/active/plan-2026-12-25-online-offline-graceful-handling.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1232
    at: 2026-12-25T13:57:18.940Z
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
created_at: 2026-12-25T13:52:40.544Z
updated_at: 2026-12-25T19:51:16.984Z
extensions:
  linear:
    id: 717bbd0e-6067-4953-a622-52b0492e8cc6
    linked_at: 2026-12-25T13:56:35.015Z
---
End-to-end effort to make Metabrowser aggressively fast and current online while degrading gracefully across offline, low-bandwidth, flaky-API, blackholed-network, and sleep/wake scenarios (including full cloud-mirror offline usability), with a green/yellow/offline Refresh button indicator + hover details and a lightweight fault-injection simulation harness. Anchored by docs/project/reviews/review-2026-12-25-offline-online-graceful-handling.md (reconciled at a7c9323e7).
