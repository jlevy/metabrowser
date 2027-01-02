---
type: is
id: is-01mbaf78h4wzpzbhjtthx91j82
title: Protocol-first trusted plugin backends and live per-repo activation
kind: epic
status: in_progress
priority: 1
version: 19
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1464
    at: 2027-01-02T05:58:04.430Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1477
    at: 2027-01-02T18:07:56.100Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1478
    at: 2027-01-02T18:07:56.101Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1479
    at: 2027-01-02T18:07:56.101Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1480
    at: 2027-01-02T18:07:56.101Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1481
    at: 2027-01-02T18:07:56.101Z
labels:
  - linear
  - Feature
dependencies: []
child_order_hints:
  - is-01mbaf7t3bp11bhmptync6d9mx
  - is-01mbaf85dfpvyevd21dbf0tvxt
  - is-01m78fw1hhp9r4ft3hze7a8x8j
  - is-01mbaf8tazkq9ty59m9fy7kg4p
  - is-01mbahqaxcjedxt0w8m4f7dks5
  - is-01mbanxj89j82avwbqp3r1n1hn
  - is-01mbapddwq5384qpsny1410qjq
  - is-01mbapdkjdphffgd0cc7b3pj5d
  - is-01mbaph051qt0bd3g2d4y05yf4
  - is-01mbaph2erag6r5ykq9w7r2kh9
  - is-01mbaph4d483btt2m2t966vgc6
  - is-01mbaph6b267808xg6b24t6e37
created_at: 2027-01-02T05:51:06.274Z
updated_at: 2027-01-02T18:07:56.546Z
extensions:
  linear:
    id: 9be5da7e-7139-4185-be80-bdcc2aba4bdd
    linked_at: 2027-01-02T06:13:41.272Z
---

## Notes

Formal GitHub Stack #1482 open and 100% green on hosted CI (awaiting morning review; do not merge): #1464 (Layer 1 spec), #1477 (Layer 2 protocol core + helper), #1478 (Layer 3 live overlay + ControlServer + CLI), #1479 (Layer 4 browser activate(mb) + mb.federate), #1480 (Layer 5 passive discovery + trust registry + guardian + macOS contract), #1481 (Layer 6 federated log adapters, table sources, containers + stack-review guide). Seven tentative-decision beads (mb-mowk, mb-d2cj, mb-cb7b, mb-5p3p, mb-2emx, mb-4c11, mb-603k) and macOS SwiftUI follow-up mb-85ea remain open for review.
