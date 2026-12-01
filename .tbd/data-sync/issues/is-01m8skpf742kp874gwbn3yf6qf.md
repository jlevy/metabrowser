---
type: is
id: is-01m8skpf742kp874gwbn3yf6qf
title: "Phase 0: align the contract with fdu's rules on the Python provider, then vendor fdu"
kind: feature
status: in_progress
priority: 1
version: 13
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skphpjxxj45gs2f44j460f
parent_id: is-01m8skp2883hjbds8e41zaknj1
child_order_hints:
  - is-01m8sxrxyytvs945h519df0rff
  - is-01m8skph5xngnkcrrm5z4q9xqd
  - is-01m8skpg75k6ade0gc547my2e0
  - is-01m8sxryq6zbhxywnzyzycphwh
  - is-01m8sxrzf7yck7wbyerdgj3z1z
  - is-01m8skpgnx13qyh0ccy4ezbm85
  - is-01m1mva0attgkp1h6b4h0d8ymd
  - is-01m8skpfpp7qha42tckd29eyat
hold: null
hold_until: null
created_at: 2026-12-01T20:10:49.956Z
updated_at: 2026-12-01T23:12:38.889Z
started_at: 2026-12-01T23:10:54.319Z
---
Phase 0 of docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md. Starts now: Python is the only provider, and steps 0.1 to 0.7 need nothing from fdu. Step 0.8 waits for fdu stack #228 (#219 to #235 and #242) to merge into fdu main. One stack, one pull request per step, in this order:
0.1 mb-afth: an inventory error answers a typed 503 (port claude/mb-groundwork-5-typed-503, 614d4eff2).
0.2 mb-1q35: conformance asserts semantics; goldens name no provider.
0.3 mb-r6b0: filtered and grouped trees complete or limited; keep or delete GroupedTreeQuery by measurement.
0.4 mb-pxgs: type groups hold files only, symlinks in their own Group by group, presets by registry group id (maintainer decision 2).
0.5 mb-ta8h: one read fits fdu's per-read bound; prioritize replaces its set with fdu's path bound; pending-tally sample fits one read.
0.6 mb-bxty: discovery-budget edge per fdu's resource_budget rule (closes mb-8lc3); max_work edge pinned (Q8); ignore rule outside a repository per Q7 once confirmed.
0.7 mb-iyu7: text-mode metab --walk through the coordinator; --stream stays the walker's record sequence by design.
0.8 mb-gkaf: vendor fdu at stack #228's merge.
