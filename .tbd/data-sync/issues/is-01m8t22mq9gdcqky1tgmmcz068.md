---
type: is
id: is-01m8t22mq9gdcqky1tgmmcz068
title: "Address PR #1003 review B: symlinks group, Phase 0 dependencies, --stream, and fdu citations"
kind: task
status: closed
priority: 1
version: 13
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8skpep7z3e0y8nk1skbdct6
child_order_hints:
  - is-01m8t234w69pgj7wnsem93f96v
  - is-01m8t235arj1wgky341s42kwrb
  - is-01m8t235qwdpkpfwxrpzztjt6t
  - is-01m8t236500721mknxnj6x5d22
  - is-01m8t236jjxq0khfw508jh87yx
  - is-01m8t23714n4eyqmwr90a96npa
  - is-01m8t237ehkjefzy0emd8166h8
  - is-01m8t237vwsmg2b8b8ggmw5cq7
  - is-01m8t2389ahk715dkfyxcmfjav
  - is-01m8t238nbhny3ry58q5hg29s1
hold: null
hold_until: null
created_at: 2026-12-02T00:22:08.873Z
updated_at: 2026-12-02T00:58:24.882Z
started_at: 2026-12-02T00:22:33.031Z
closed_at: 2026-12-02T00:58:24.881Z
close_reason: "Review B on #1003 addressed in 1f573a6a8 (head 1f573a6a8d51d5f4323349d646bce4fbc75197cd); all 10 findings fixed, applying the maintainer decisions of 2026-12-02; CI run 46779736152 green; dispositions https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B (follow-up, round 2) on jlevy/metabrowser#1003 at 1982203a1: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250. 3 Medium (B1-B3), 6 Low (B4-B9), 1 suggestion (B10). Maintainer decisions of 2026-12-02 apply: Q7 follows fdu outside a repository (Open Question 1 closed, step 0.6 unblocked, Phase 0 beads rewired to real dependencies); symlinks get their own Symlinks group after Other on every Group by surface, Git revisions included, with a contract kind selection; metab --walk --stream reads the selected provider's change feed (step 0.7).
