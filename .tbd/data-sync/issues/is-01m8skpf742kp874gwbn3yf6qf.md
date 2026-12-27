---
type: is
id: is-01m8skpf742kp874gwbn3yf6qf
title: "Phase 0: align the contract with fdu's rules on the Python provider, then vendor fdu"
kind: feature
status: open
priority: 1
version: 20
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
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
  - is-01m7m8vayaa2b20scmz2ncd7d3
hold: null
hold_until: null
created_at: 2026-12-01T20:10:49.956Z
updated_at: 2026-12-27T15:40:09.660Z
started_at: 2026-12-01T23:10:54.319Z
---
Phase 0 of docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md. Started: 0.1 is in progress. Steps 0.1 to 0.7 need nothing from fdu; 0.8 waits for fdu stack #228 (#219 to #235 and #242) to merge into fdu main. One pull request per step; a step waits only for the steps it needs (maintainer decision of 2026-12-02 on review B2): 0.2 before 0.3 and 0.6; 0.3 -> 0.4 -> 0.5; 0.1, 0.7, and 0.8 need no other step. So 0.2 to 0.5 are one stack, 0.6 stacks on 0.2, and 0.1, 0.7, 0.8 start from main.
0.1 mb-afth: an inventory error answers a typed 503 (port claude/mb-groundwork-5-typed-503, 614d4eff2). In progress.
0.2 mb-1q35: conformance asserts semantics and bounds; two-way registry check from f3b17e199. The goldens' provider name moved to step 1.5 (review B10).
0.3 mb-r6b0: filtered and grouped trees complete or limited; the contract owns the filter's rules (d4b11b248); delete three unused fields; keep or delete GroupedTreeQuery by a paired build_corpus measurement.
0.4 mb-pxgs: type groups hold files only; a Symlinks group after Other on a folder, a Git revision, and the diff sidekick, selected by a new contract kind selection; presets by registry group id (decisions 2 and 5).
0.5 mb-ta8h: one read fits fdu's per-read bound, counted by fdu projection; each bound names its fdu source or none; prioritize replaces its set; pending-tallies fits one read with a bounded child count.
0.6 mb-bxty: discovery-budget edge per fdu's resource_budget rule (closes mb-8lc3); max_work edge pinned (Q8); outside a Git repository, .gitignore files at or below the root (Q7, decision 4).
0.7 mb-iyu7: metab --walk reads the selected provider: unfiltered text through the coordinator, --stream through the live feed's snapshot and change projection (decision 6); the contract states that a lifecycle change is a change batch.
0.8 mb-gkaf: vendor fdu at stack #228's merge.

## Notes

2026-12-02 (review C2, C4 on #1003): order revised. 0.2 comes before 0.3, 0.6, and 0.7 (new dependency mb-1q35 blocks mb-iyu7). 0.2 to 0.5 are one formal stack. 0.6 and 0.7 are not layers of it: each is based on main and lands after 0.2 merges, updated from main first, so its conformance case is written in 0.2's registry. 0.1 and 0.8 need no other step. The GroupedTreeQuery keep-or-delete decision moved from 0.3 to the start of 0.5, after 0.4 lands, so the measurement counts 0.4's Symlinks group. Supersedes the description's "0.6 stacks on 0.2, and 0.1, 0.7, 0.8 start from main".
