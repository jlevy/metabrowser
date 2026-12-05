---
type: is
id: is-01m93pvkwfp12qemjaeasv92eh
title: Include Codex sessions with seconds-only timestamps in cold history
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1074
    at: 2026-12-05T18:34:13.787Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:18:28.622Z
updated_at: 2026-12-05T18:45:20.202Z
started_at: 2026-12-05T18:18:57.710Z
closed_at: 2026-12-05T18:45:20.201Z
close_reason: "Implemented and pushed on #1074 at 0efc958ba. Cold and warm usage totals and mixed timestamp ordering were verified in the focused suite. Hosted qualification remains tracked in mb-ea6m."
resolution: null
duplicate_of: null
---
Cold Codex historical discovery omits sessions when updated_at_ms is null and updated_at is populated. Match the fallback already used by normal session summaries and turn activity. Verify that cold and post-index history include the same supported rows.
