---
type: is
id: is-01m8hj8h41e2h8xzznm95n3bpq
title: Unify page history and add native Back, Forward, and URL controls
kind: feature
status: closed
priority: 2
version: 20
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hj8hnhgn8342g68ddfp1ra
  - type: blocks
    target: is-01m8hsk1j3j63phape41hbvq5f
child_order_hints:
  - is-01m8hp1wznsa5nmb52cyekcmb6
  - is-01m8hp1xrk0r5pt9a5dc0b8qef
  - is-01m8hp1yg64decx13svd9pde09
  - is-01m8hp1z3amzj1rf3m309t1hcc
  - is-01m8j4g528gsf9jr49dgxvt1gb
  - is-01m8j4g5xknyrgcx6tmhdj5zhy
  - is-01m8j585db6hsd3xg4egqnw3dx
  - is-01m8jxgm8wn002rax31cqnh4xr
hold: null
hold_until: null
created_at: 2026-11-28T17:11:49.109Z
updated_at: 2026-12-25T01:48:44.002Z
started_at: 2026-11-28T18:18:06.017Z
closed_at: 2026-11-29T05:44:03.854Z
close_reason: "The navigation stack #942 passed exact-head Linux and macOS workflows across #930, #940 and #941. Browser and native history, branch freshness, pinned revisions, clipboard, and title-bar layout were verified end to end. Independent reviews, guides, and disposition replies are published."
resolution: null
duplicate_of: null
---
Implement phase 1 after the draft spec is reviewed. Preserve browser history and verify equivalent macOS buttons, menus, shortcuts, and link copying.

## Notes

Phase 1 is implemented in draft PR #930 on codex/native-navigation-history. Its six-step guided review resolves against commit 112a60b6d. Linux and macOS CI passed, including Chrome navigation, native history and the macOS build and packaging. The design and Astra review are in PR #927. The remaining interactive title-bar acceptance is in mb-ovom, and source-qualified Git history is tracked in mb-flot.
