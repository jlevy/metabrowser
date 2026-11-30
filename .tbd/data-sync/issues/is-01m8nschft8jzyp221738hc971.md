---
type: is
id: is-01m8nschft8jzyp221738hc971
title: Preserve Overview height when an indexing rollup arrives mid-collapse
kind: bug
status: closed
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/980#pullrequestreview-6108913506
    at: 2026-11-30T08:33:53.664Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8nr7n118cvz2qskhax2pjzf
hold: null
hold_until: null
created_at: 2026-11-30T08:33:18.328Z
updated_at: 2026-11-30T09:20:51.678Z
started_at: 2026-11-30T08:33:31.585Z
closed_at: 2026-11-30T09:20:51.678Z
close_reason: "Merged PR #980 at 996b8c10b with independent correctness and performance approvals on 92e9adacd. Full local lint, 11308 parallel tests, 84 serial tests, 100 Chrome tests and 168 goldens passed, as did exact hosted CI. Release timing comparisons remain under mb-newf."
resolution: null
duplicate_of: null
---
Review B1 for PR #980. During nested and parent collapse, a newer hidden rollup must not paint additional detail rows. Retire the previously painted family rows and apply the newest model when Details opens. Capture the unchanged geometry and next-open model in real Chrome.
