---
type: is
id: is-01m91e6gn5fm6ct2sx3z0f44h4
title: Rebase the Agents stack after the CLI release
kind: task
status: closed
priority: 2
version: 13
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47423336736
    title: Conflict verdict with all feature jobs passing
    at: 2026-12-04T21:09:32.793Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47427013465
    title: Rebased Agents hosted verdict
    at: 2026-12-04T21:18:32.768Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47555967577
    at: 2026-12-05T19:07:41.099Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47557491427
    at: 2026-12-05T19:07:41.100Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
child_order_hints:
  - is-01m93qcgyvk07rnxbfhgmjeq6p
  - is-01m93tcjdm6bqg56836nyxmqd5
hold: null
hold_until: null
review: null
created_at: 2026-12-04T21:08:39.714Z
updated_at: 2026-12-05T19:26:06.314Z
started_at: 2026-12-04T21:09:32.367Z
closed_at: 2026-12-05T19:26:06.313Z
close_reason: Formal GitHub stack 1064 has all ten exact draft heads green. Verified the native stack membership, pinned engineering reviews, individual guides, all twelve stack-guide steps and links, and the latest product integration at 22655e46ad (run 47557491427). Shared local and hosted fixture defects remain tracked separately.
resolution: null
duplicate_of: null
---
The final exact #1091 hosted run passed all 19 executed jobs, but ci-ok detected a merge conflict against main after #1096. The merge touches docs/design-system.md, the GitHub pull page, and the plugins CLI transcript. Resolve at the owning layers while retaining the formal stack and current working copies.

## Notes

Rebased all ten stack layers in an isolated clone over 8123c583, preserving real native hooks, the release Markdown dependency and diff-table guidance, and inline PR metadata. Astra reviewed the six conflict-resolution patches in the 61-commit range comparison. All ten rebased drafts and their exact guided reviews are published and verified in stack 1064. Default preview confirmed serving e25ed9dd6. Rebased hosted run 47427013465 is in progress.

Status reconciliation: lower draft heads #1061 through #1090 still show failed checks. The common unit failure is the consumed changelog fragment link in experiment 151. Main contains its correction (e080db5e1) and the integrated tip contains the equivalent fix (e4bb6b580). Current main CI 47484928889 and integrated draft CI 47468682639 are green. Update and qualify the owning layers against current main before merge.

Some lower runs also recorded browser failures before or around startup (GitHub stacks/Chip affordance) and an agent-usage fetch timeout on #1074. Use new lower-layer runs to distinguish any reproducible browser regressions from those older failures.

All ten drafts were rebased and pushed on main 64f7afb88, with an exact range comparison. Eight of the rebased heads passed hosted CI, the #1085 usage fixture timed out before navigation (mb-mse7), and both #1091 runs were cancelled. The next local commits place defensive SQLite reads, seconds-only Codex history, the palette contract, and the Chrome fixture fix on their owning layers. The #1085 focused scenario passed locally. Fresh hosted qualification for the resulting heads remains open.

The prior integrated top e69acee25 passed 20 hosted jobs (47555967577). The earlier #1081 fixture reproduced missing Codex while polling, so the readiness test moved from #1085 down to the originating #1074. Rebase changed no application bytes and produced an identical top tree at 22655e46ad. Latest hosted run 47557491427 and owning-layer run 47557490031 started. The known Files layout flake passed on retry in #1071 (47555474843 attempt 2).
