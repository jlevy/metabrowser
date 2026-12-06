---
type: is
id: is-01m93vzqzt68kxhh13tfkr5vva
title: Qualify Codex and Claude desktop chat UX parity
kind: task
status: in_progress
priority: 2
version: 23
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-05T19:54:02.938Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47562178957
    title: Hosted verification for the parity plan
    at: 2026-12-05T20:01:34.051Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47565256574
    title: Recorded Conversation implementation verification
    at: 2026-12-05T20:31:02.533Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m9019hpzj3xq1n0pwvda3gf2
child_order_hints:
  - is-01m93w5wq4zzk9wtyfr1p2zj9w
  - is-01m93w5xq22wgeg15kytn90exc
  - is-01m93w5ytyt3dk0h7rkr7z98ex
  - is-01m93w5zv0ham4nrx576h0fpxk
  - is-01m93w60w37dhpbp4at9vt74jm
  - is-01m93w61zvfd585g9h70tjmr9x
  - is-01m93w631q5jes576rtz9q1wy0
  - is-01m93w6eqxfp0kgehssfd48ms7
  - is-01m96ehwjg4e03q0d7aqm3e8rm
  - is-01m96hhq1zscge7nc8wjrnphrz
  - is-01m96hhvjk9jjgk3ctdpes3bqr
  - is-01m96hzfhfv7067zs8747cfp7q
  - is-01m96j70he4dcn3e7zwfv9hdhf
  - is-01m96jced6z60fts40cadqh3r3
hold: null
hold_until: null
created_at: 2026-12-05T19:48:06.776Z
updated_at: 2026-12-06T20:58:00.481Z
started_at: 2026-12-05T19:49:41.608Z
---
Use the agent-chat parity workbook to verify Codex and Claude Code Desktop against Metabrowser on matched transcripts. Capture reader gaps separately from provider-native control capabilities. Track attachments, structured tool and diff cards, task state, transcript navigation and live lifecycle coverage.

## Notes

Baseline matrix and walkthrough prepared. Metabrowser at 22655e46ad passed its nine Conversation route tests plus the nested Codex and Claude Chrome scenario. Codex desktop inspection was blocked and Claude Desktop timed out twice, so the vendor guides and Codex screenshot ground the baseline. Keep open for matched native runs, fixture coverage and filing the concrete implementation gaps.

The live Agents plan now defines accepted Conversation replay, matched desktop verification and capability-gated controls. Eight child beads carry the implementation and walkthrough; mb-nvzl depends on mb-bq74. Plan commit 6a4386d34. Existing subagent and archive beads remain linked from the plan.

Plan-only head 6a4386d34 passed all 20 hosted checks in run 47562178957. Both repinned guides render. Native walkthrough remains open, as do all seven implementation or integration beads.

Recorded Conversation implementation at draft head 3972b24f9 passed 113 focused tests, both CLI transcripts and the full lint gate. All 20 hosted checks passed in 47565256574, with the unused stack-integration job skipped. The PR and stack review guides render at that head. The local aggregate started before the final typography and keyboard corrections and was stopped after exact-head hosted verification. Native desktop parity and the follow-up capabilities remain open.
