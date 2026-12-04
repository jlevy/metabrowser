---
type: is
id: is-01m91mw7pga0gqk1esmahrnvvj
title: Render Conversation Markdown fragments with the shared inert KPress renderer
kind: feature
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T23:17:21.851Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m91kv40g91tvwkytekkk7re1
child_order_hints:
  - is-01m91nj6g69jcdndgk4x3v934a
hold: null
hold_until: null
review: null
created_at: 2026-12-04T23:05:22.895Z
updated_at: 2026-12-04T23:17:22.565Z
started_at: 2026-12-04T23:07:45.112Z
closed_at: 2026-12-04T23:17:22.309Z
close_reason: "Implemented at ffd358274 in formal stack #1064, draft PR #1091. Verified real Codex prompts, bubbles, collapsed activity, rendered Markdown and original Tree/Source, plus focused Chrome, design tests and API/browserless golden transcripts. Broader CI qualification remains in mb-0vpi."
resolution: null
duplicate_of: null
---
Use Metabrowser’s bounded KPress text renderer and inert HTML allowlist for assistant Markdown in Conversation. Keep loading lazy and preserve text fallback when a fragment cannot be rendered.
