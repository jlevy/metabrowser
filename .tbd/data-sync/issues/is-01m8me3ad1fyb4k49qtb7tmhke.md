---
type: is
id: is-01m8me3ad1fyb4k49qtb7tmhke
title: Align vertical spacing on pull, commit, and stack overviews
kind: bug
status: closed
priority: 2
version: 10
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/965
    at: 2026-11-29T21:55:03.160Z
delegate: codex@spud10.local
labels:
  - design-system
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m7wys8y3epj61gncgjakhsd0
child_order_hints:
  - is-01m8mkr6ynwg2npy8ym3mxsn4r
  - is-01m8mpja43gwjvwye1yvf87bzr
hold: null
hold_until: null
created_at: 2026-11-29T19:56:47.390Z
updated_at: 2026-11-29T22:59:13.128Z
started_at: 2026-11-29T19:58:19.932Z
closed_at: 2026-11-29T22:59:13.127Z
close_reason: "Merged #965 at e2ff314ad227919a9681990d15be9a7ef85e9e68 after exact hosted CI attempt two passed and Astra reviewed the final layout, font sizes and narrow pane geometry."
resolution: null
duplicate_of: null
---
Audit vertical spacing among status, opened/merged ages, author/merge summary, refs and labels, and change statistics on pull overview and the analogous commit and stack overview rows. Give these related layouts shared spacing and alignment tokens. Deliver a separate PR with real layout tests and an independent Astra technical/design review, then follow the repository merge workflow.

## Notes

Committed spacing implementation at 464283afd7e59321baf58b0fc39d9aee9c7649e0. Chrome 152 baseline: Pull metadata boxes varied from 16 to 26 px, with 9 px gaps around size versus 6 px elsewhere; Commit rows were 21 px with a 24 px summary. Shared measured envelope now centers compact content with one gap, including wrapped Commit refs. Header disclosure controls fill the envelope, preserving the Stack toggle baseline while opening. Current focused overview/design batch: 103 passed in 272.79 s. Broad verification reached 11,281 passing parallel tests and 79 passing serial tests; old geometry oracles were corrected and current focused cases pass. Separate unchanged-code load/environment failures are tracked in mb-8kpf, mb-103q, and existing mb-vk94. Normal push quality gate is running before standalone guided PR publication; independent Astra review and merge remain with coordinator.

Review A fixes pushed in 0bdab30b3fed2c1f80b1064c3614041848a4c795 on PR #965. A1 resolved with a common registered inherited length and real Chrome minimum-font invariants; A2 narrowed source assertions to token ownership. make format lint-check passed; 160 focused checks passed in 390.64 s. Full Actions run 46314032351 passed at that exact head. All three guided steps and eleven references validated ready. Dispositions: https://github.com/jlevy/metabrowser/pull/965#issuecomment-7263233998. Review A parent mb-wjip and findings mb-hrbe/mb-hyzb are fixed; coordinator retains independent follow-up review and merge, so mb-wdoq remains in_progress.
