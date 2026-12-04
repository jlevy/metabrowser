---
type: is
id: is-01m91kmwtkezvgj1227djr58jj
title: Keep the speedometer live and move Follow to Model history
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T23:17:20.198Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m91as51e5pemn5f697zcb3fs
hold: null
hold_until: null
review: null
created_at: 2026-12-04T22:43:53.810Z
updated_at: 2026-12-04T23:17:22.274Z
started_at: 2026-12-04T22:49:33.030Z
closed_at: 2026-12-04T23:17:22.274Z
close_reason: "Implemented at ffd358274 in formal stack #1064, draft PR #1091. Verified real Codex prompts, bubbles, collapsed activity, rendered Markdown and original Tree/Source, plus focused Chrome, design tests and API/browserless golden transcripts. Broader CI qualification remains in mb-0vpi."
resolution: null
duplicate_of: null
---
Keep polling and animating the live meter while its dashboard is visible. Move the shared Live toggle beside the Model history time range, where it freezes history and turn activity. Changing the bar interval must continue to use the live clock.
