---
type: is
id: is-01m914awqme74ftn1qbvvvpzm9
title: Review and verify both view-layout PR layers
kind: task
status: closed
priority: 2
version: 24
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1090
    at: 2026-12-04T19:43:00.501Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T19:43:00.502Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47431191487
    at: 2026-12-04T21:52:59.764Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47446170582
    at: 2026-12-04T23:22:52.954Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47468682639
    title: Integrated Agents draft with request feed
    at: 2026-12-05T17:46:25.900Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555967577
    title: Latest Agents overview integration run
    at: 2026-12-05T18:52:43.676Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47557491427
    title: Current exact integration run after fixture relocation
    at: 2026-12-05T19:07:40.269Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m912w1ajv9te17p6znvc993m
child_order_hints:
  - is-01m91dvhgy6hqsfxbwc43nrg2x
  - is-01m91e6gn5fm6ct2sx3z0f44h4
  - is-01m91f2kh2pmsftfecfw78xcmv
  - is-01m91kqzqtpe6162qz396jwck8
  - is-01m93pjebbdjyfg2fv2wbjgh4k
  - is-01m93pvkd0aajebabkna8tay90
  - is-01m93pvkwfp12qemjaeasv92eh
  - is-01m93q2r5ycemnj23gvjvbxy8r
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:16:17.394Z
updated_at: 2026-12-05T19:26:06.323Z
started_at: 2026-12-04T19:05:55.907Z
closed_at: 2026-12-05T19:26:06.323Z
close_reason: Formal GitHub stack 1064 has all ten exact draft heads green. Verified the native stack membership, pinned engineering reviews, individual guides, all twelve stack-guide steps and links, and the latest product integration at 22655e46ad (run 47557491427). Shared local and hosted fixture defects remain tracked separately.
resolution: null
duplicate_of: null
---
Run browser design and functional review, record evidence in the plan spec, add changelog and guides, and verify the formal remote stack and both exact-head CI results.

## Notes

Stack 1064 verified. Earlier layers #1081, #1085 and #1090 passed. On #1091, Chrome covered the real Codex and synthetic wide/narrow layouts in both themes, all four intervals, six-hour backfill, disclosure updates and large-log Conversation. Astra reproduced and verified the held-read fix. Hosted d61ff1d2e caught three design-system gaps and a 20-second Chrome wait. Follow-up e955aa699 uses lazy SDK formatNumber, registers disclosures, condenses axis text, and verifies interval selection before waiting. All 164 focused design and asset tests, strict browser types and an isolated 3-case GitHub checkout rerun passed. The full local run was stopped after an unrelated GitHub checkout fixture timed out and a worker died. Exact hosted qualification remains in progress.
Chart follow-up cc7b96cf7 is pushed at the apex of formal stack #1064. Real Codex and Chrome verified the independent selectors, six-hour backfill, labeled model rows, staggered animation and reduced motion. Beads mb-afqz, mb-7dek and mb-3tpa are closed. Full local verify reproduced unrelated Git checkout/fixture worker timeouts with three workers (mb-4y3q). GitHub cancelled the obsolete e25ed9dd6 run after intervention. The exact cc7b96cf7 run 47431191487 has four initial jobs queued and no runner starts after ten minutes, alongside the repository CI backlog. Keep this review bead open for the hosted verdict.
Agent cockpit follow-up ffd358274 and documentation-only e4bb6b580 are pushed. All six user-facing beads closed with a real browser check (initial prompt recovered, shared Tree/JSON Source and lazy KPress Markdown), focused nested Conversation and usage Chrome tests, 101 focused Python/design tests, and five golden files. Broader local Agents navigation timed out before reaching Agents. Hosted ffd358274 had two unit failures on the stale release evidence link already corrected on main; e4bb6b580 carries that single link and both local test modules passed (387 tests). Exact hosted rerun 47446170582 remains tracked here.
Hosted CI 47446170582 finished successfully at draft head e4bb6b580 with all 28 jobs green.

The integrated draft at 4b52c586 passed all 28 hosted checks including stack integration and ci-ok. The lower layout and meter layers still show failed checks on older heads. Retain the bead until lower review and fresh qualification are recorded. The full local run was stopped after equivalent hosted checks passed.

Reconciled the December live Agents, view widths, and November Operations specs. New tracked work covers indexed Markdown (mb-4pu9), Claude summary invalidation (mb-gh12), cold exact-source nested Claude conversations (mb-tu0f), SQLite boundaries (mb-8gcj), cold timestamp fallback (mb-bga0), the documented chart palette SDK (mb-gky9), and hosted fixture readiness (mb-mse7). Exact local stack integration and hosted checks remain the gate.
