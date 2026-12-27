---
type: is
id: is-01m0r8xt95921dabcddjjm7csf
title: Implement and evaluate the fdu inventory provider
kind: feature
status: closed
priority: 1
version: 47
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r7eg6f4a4xee33ryv8sjfs
child_order_hints:
  - is-01m0tc6jhy1c64c4z6m3z2xxtq
  - is-01m0tgwqjj6w5awgwbgqtk1mqe
  - is-01m0txhaybmj82ym2wcm85zz0b
  - is-01m0tytbmjsb46bnmh5134r5tg
  - is-01m7kp7j7g54v20azrhzrss82w
  - is-01m7kp7jjzwzxk91zzc8bwtbj4
  - is-01m7kp7jy30bn8dbgp2rb2q4qn
  - is-01m7kp7k8sq30h8fsrw6x5c0gc
  - is-01m7kp7kkvd7mqey9qswckbk82
  - is-01m7kp7kywbn845wb69cy1aca0
  - is-01m7kp7macfgf1hykxf2vy49ma
  - is-01m7kp7mn0pb2xvh3cwa7akam7
  - is-01m7kp7n0ew0br72a5f20rdpah
  - is-01m7kp7nba9sw577y4k2cesvbb
  - is-01m7kp7nppf4swardrp6c2gj8y
  - is-01m7kp7p1np55ak0r9cz02fsex
  - is-01m7kp7pdbd237kbtma6kv9p0x
  - is-01m7kp7przq129yanbjfmr6kpm
  - is-01m7kp7q43wpwgn8qatzgvqjwr
  - is-01m7kp7qf40tbnx48zc2myjcbr
  - is-01m7kp7qstpnem1zdnvznm2veb
  - is-01m7kp7r5gs472n9g927516cpk
  - is-01m7kp7rgntx2bzfsp2836gyw9
  - is-01m7kp7rwg98164mggx64spn2j
  - is-01m7kp7s7mp21yntm16hx21cv6
  - is-01m7kp7sjq0vq764bt925h5bx3
  - is-01m7kp7sy55e31vh95940sr8cx
  - is-01m7kp7t8wdy5ng1warp2dn5yh
  - is-01m7kp7tkg5gpjb3vy3e2g6b42
  - is-01m7kp8pp3yx6b4xcad1da0y1n
  - is-01m7krf558hqc66yc8d6qabedg
  - is-01m7m17dpsrh1qmdx50e08xkzn
  - is-01m7m2w3gwk2bvqnvhjezdkt06
  - is-01m7m8vayaa2b20scmz2ncd7d3
  - is-01m7m8vbb7qh84gcfdrd70g7w7
  - is-01m7p4c19n2bybj7mna4qgwean
  - is-01m7bbsczjpsn8sc1xpj7vbhad
  - is-01m8nq562m1nw5hewqbvvvn29g
  - is-01m8nq56rg8dcanxchfpe19tna
  - is-01m8nq57h3ymc9q0ve4zj47vp2
  - is-01m8p7epjgyjj2rxt7cvpxavdr
  - is-01m8pcdv26gh67f9rxq2dkg7k6
review: null
created_at: 2026-08-23T21:37:47.300Z
updated_at: 2026-12-27T15:40:37.851Z
closed_at: 2026-12-27T15:40:37.851Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Phase 2 of the inventory-provider implementation plan. Prove the real PyO3 seam, implement the fdu Rust library behind the same InventoryHandle contract without mirror state, run the shared parity and reliability suites, measure Python versus fdu at the engine/server/browser layers, and add automatic selection only if the adoption gates pass.

## Notes

Final PR101 review establishes native adoption gates: native aggregate projections without rebuilding a Python inventory graph, recovery/session policy (mb-6o0l), useful pinned-page completion and explicit eviction under churn (contract now states semantics; current Python behavior fixed in mb-6elt), text/stream walk semantics (mb-iyu7), and measured binding/readback costs (mb-l2eh). The Python stack can merge separately after full verification.

2026-11-20 audit: The merge-ready groundwork stack (mb-r75q) is open as draft PRs #498, #501-#503, #507, #508, #518-#520; the owner marks them ready and merges. The switchover (mb-urh5, mb-e9uw) is deferred to the next release, and the upstream fdu groups (mb-xd56, mb-sdqe, mb-bve2, mb-77tq, mb-pvc4) wait on fdu.
