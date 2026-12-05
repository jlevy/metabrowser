---
type: is
id: is-01m93qxse2vnq0t91bq8k3yvnw
title: Reconcile archive and stack-view reference wording found in review
kind: task
status: closed
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-05T18:52:42.477Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pjebbdjyfg2fv2wbjgh4k
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:37:08.406Z
updated_at: 2026-12-05T18:52:45.059Z
started_at: 2026-12-05T18:42:17.797Z
closed_at: 2026-12-05T18:52:45.057Z
close_reason: Corrected the provider archive, stack behavior transcript, and open-scope text in the live Agents plan. Focused docs and CLI transcript checks passed at e69acee25.
resolution: null
duplicate_of: null
---
The Agents reference still describes zstd as entirely unreadable, though historical usage supports bounded archive reads. Preserve the distinction from Conversation sourcing indexed events. The stack page golden introduction also still describes the removed bodyInColumn output. Update both descriptions to match their covered behavior.
