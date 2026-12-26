---
type: is
id: is-01ma7gv981qj12njsytmqckv4s
title: "Phase 1: Unified Issues/PR WAL catalog, faceted filtering/sorting, Issues (I) tab, and /issues + /pulls list parity"
kind: feature
status: closed
priority: 1
version: 23
spec_path: docs/project/specs/active/plan-2026-12-24-github-issues-and-pr-parity.md
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01ma7gvaaaagkbeedp2acjebhh
parent_id: is-01mamkmd3m7wsbmp0zwep1gmgx
child_order_hints:
  - is-01mamkmkxphqkgen7qgcgfa8r3
  - is-01mamkmmgbjyyp2z56v8mwqgnq
  - is-01mamkmn24894jzayf0r2bf9sf
  - is-01mamkmnkc45jw4bgs8chsbenb
  - is-01mamkmp52fstap15x5db23e3k
  - is-01mappr9b4bwdnf2cmv9arqsdn
  - is-01mappr9yhq9nexa68ahcc7aw8
  - is-01mapprahs2ehpbgy2f3bpzjq0
  - is-01mapprb4ajmbwggxha69gsrv9
  - is-01mapq03pvr0xyecf6z79rvs73
  - is-01mapq048295k9mtg9gxpgtact
  - is-01mapq0532adz9qcpd6fb2yjbd
  - is-01mapq05n8760f3yqwbdh43pr9
  - is-01mapq0679xq2tdn1xc4xjvmja
  - is-01mapqtydt0ww45y1k5ya5t021
hold: null
hold_until: null
review: null
created_at: 2026-12-19T16:06:05.823Z
updated_at: 2026-12-26T05:26:14.020Z
started_at: 2026-12-24T18:05:54.704Z
closed_at: 2026-12-26T05:26:14.020Z
close_reason: "Merged to main in Stack #1205 (#1200-#1204, merge commit 5ab513f274173d28dcd39cd5fe971477f7abd64e)"
resolution: null
duplicate_of: null
---
Implement Phase 4 of plan-2026-12-14-repository-pulse-and-overview.md (superseding mb-9rrc): issue_checkpoint, issues, issues_fts, and issue_refresh_stamps tables in catalog.sqlite3, Issues (I) main tab beside Pulls (applying OD-8: sqlite/fsqlite Info -> D, folder Files -> L), /issues list on mb.objects.mountList, offline Quick Search (#N + FTS5), and updates issues source.

## Notes

Stack #1205 (Phase 1: PRs #1200-#1204), rebased on origin/main 387945585 (#1226+#1224). All 15 formal GitHub reviews published.
- #1200 (438b602b5): FIXED & pushed (mb-x7m2 closed). Dispositions posted.
- #1201 (dcca9efb0): FIXED & pushed (mb-mxzp closed; C6 deferred to new bead). Dispositions posted.
- #1202 (97abf2a77): Review A open -> mb-7sez.
- #1203 (de3fd01d3): Reviews A-D + user beads mb-tqi5, mb-ajcn, mb-ecqn, mb-v2cb open -> mb-0a9r.
- #1204 (9e62c2d0d): Reviews A, C open -> mb-elra.
