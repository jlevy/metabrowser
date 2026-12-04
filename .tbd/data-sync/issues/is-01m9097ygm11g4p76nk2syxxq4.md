---
type: is
id: is-01m9097ygm11g4p76nk2syxxq4
title: Keep Agents overview stable during loading and live polling
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1074
    at: 2026-12-04T10:29:59.961Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m905kb03zgwrd2yav19gvf07
hold: null
hold_until: null
review: null
created_at: 2026-12-04T10:22:49.363Z
updated_at: 2026-12-04T10:34:18.264Z
started_at: 2026-12-04T10:23:22.889Z
closed_at: 2026-12-04T10:34:18.256Z
close_reason: Chrome held all 19 layout landmarks during cold loading and delayed range changes at narrow and desktop sizes. The fix and review are linked to PR 1074.
resolution: null
duplicate_of: null
---
Keep existing charts and landmarks visible when time ranges load, the session catalog fills, and active rows change. Test slow range requests, cold discovery, narrow widths, and keyboard focus.
