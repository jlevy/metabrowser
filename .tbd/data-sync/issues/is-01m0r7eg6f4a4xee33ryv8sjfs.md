---
type: is
id: is-01m0r7eg6f4a4xee33ryv8sjfs
title: Implement the pluggable inventory engine
kind: epic
status: in_progress
priority: 1
version: 50
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/498
    at: 2026-11-20T19:14:53.712Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/501
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/502
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/503
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/507
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/508
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/518
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/519
    at: 2026-11-20T19:14:53.713Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/520
    at: 2026-11-20T19:14:53.713Z
  - kind: other
    url: https://api.github.com/repos/jlevy/metabrowser/stacks/682
    title: "GitHub stack #682"
    at: 2026-11-20T23:48:44.474Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/975
    at: 2026-11-30T06:54:16.204Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/976
    at: 2026-11-30T06:54:17.414Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/981
    at: 2026-11-30T08:21:11.733Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/982
    at: 2026-11-30T08:21:13.115Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/983
    at: 2026-11-30T08:21:14.607Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/984
    at: 2026-11-30T12:11:58.402Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/985
    at: 2026-11-30T15:58:18.835Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1003
    at: 2026-12-01T20:27:59.112Z
labels:
  - linear
  - Feature
dependencies: []
child_order_hints:
  - is-01m0r8ym1vvhwdmnx4xq48vk78
  - is-01m0r8xj4bv4bbrr65vw28d31j
  - is-01m0r8xt95921dabcddjjm7csf
  - is-01m0t5yhbk3cds1j6x33pvaf26
  - is-01m0t88jfkvafypd9h2sgvfz6p
  - is-01m0tb6n7zq5dvjf183rgwx1r1
  - is-01m0tbran58d9xzmdc6tx5vj2x
  - is-01m1mv9zmvtf5nnr5kjs16vq6k
  - is-01m0gzsgfwnvg4nqf3krady4tt
  - is-01m1mva0nyrz9m77r1ab7jexhc
  - is-01m1d3qcqc15jmht1zm496mjqb
  - is-01m1mva0attgkp1h6b4h0d8ymd
  - is-01m1mv9zzrzt294qxymy3bnhfh
  - is-01m1d3qscgv75446y3x56tyhbj
  - is-01kzcwmhbancvf58sxae7c6qpf
  - is-01m1mva118h2a2j3b8swefvk8y
  - is-01m7rwjtqep1zqb91jyq9pnxc9
  - is-01m8skp2883hjbds8e41zaknj1
  - is-01m9128m2ztb5t73kxqj2sj205
  - is-01m7kp7t8wdy5ng1warp2dn5yh
  - is-01m7kp7sjq0vq764bt925h5bx3
  - is-01m7kp7nba9sw577y4k2cesvbb
  - is-01m7kp7nppf4swardrp6c2gj8y
  - is-01m8p7epjgyjj2rxt7cvpxavdr
  - is-01m8p7ensc0ntk0y5f81e59htg
created_at: 2026-08-23T21:11:56.857Z
updated_at: 2026-12-27T15:42:13.289Z
extensions:
  linear:
    id: e8ad825b-dd2e-48f1-9eda-b392dc667ebf
    linked_at: 2026-11-20T19:16:27.156Z
---
Parent for the pluggable inventory engine (docs/project/specs/active/plan-2026-08-23-pluggable-inventory-engine.md; implementation plan in plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md). Phase 1, the Python reference provider behind the sealed provider contract, shipped in v0.10.0 through #74, #99, and #101 (mb-lsgg, closed). Phase 2, the fdu provider and its adoption gates, is mb-hej8.

## Notes

The semantic design and adoption gates remain in plan-2026-08-23-pluggable-inventory-engine.md. Delivery is now split by plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md into two independently shippable child features: mb-lsgg extracts the behavior-preserving Python reference provider with no fdu dependency; mb-hej8 depends on it and implements/evaluates the same contract through fdu. The atomic rollup/ETag bug mb-2cvn is a child of the Python phase. Planning work is tracked by mb-c7mk.

2026-11-20 audit: The Python provider contract is merged (#101). The fdu provider is mb-hej8; its groundwork stack is open as drafts (#498, #501-#503, #507, #508, #518-#520, tracked by mb-r75q). The review items R3.3-R4 from #101 remain.
