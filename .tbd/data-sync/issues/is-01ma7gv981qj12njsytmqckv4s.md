---
type: is
id: is-01ma7gv981qj12njsytmqckv4s
title: "Phase 1: Unified Issues/PR WAL catalog, faceted filtering/sorting, Issues (I) tab, and /issues + /pulls list parity"
kind: feature
status: in_progress
priority: 1
version: 20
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
hold: null
hold_until: null
created_at: 2026-12-19T16:06:05.823Z
updated_at: 2026-12-25T13:42:14.504Z
started_at: 2026-12-24T18:05:54.704Z
---
Implement Phase 4 of plan-2026-12-14-repository-pulse-and-overview.md (superseding mb-9rrc): issue_checkpoint, issues, issues_fts, and issue_refresh_stamps tables in catalog.sqlite3, Issues (I) main tab beside Pulls (applying OD-8: sqlite/fsqlite Info -> D, folder Files -> L), /issues list on mb.objects.mountList, offline Quick Search (#N + FTS5), and updates issues source.

## Notes

Formal GitHub Stack #1205 submitted (base: stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch): P1.1 PR #1200, P1.2 PR #1201, P1.3 PR #1202, P1.4 PR #1203, P1.5 PR #1204. All 5 layers passed Lefthook pre-push gate.
