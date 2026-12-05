---
type: is
id: is-01m93r3mkgjp4sbmpbve152wcz
title: Suspend nested agent transcripts when an enclosing activity closes
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-05T18:52:41.871Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pjebbdjyfg2fv2wbjgh4k
hold: null
hold_until: null
review: null
created_at: 2026-12-05T18:40:20.078Z
updated_at: 2026-12-05T18:52:44.332Z
started_at: 2026-12-05T18:40:51.928Z
closed_at: 2026-12-05T18:52:44.329Z
close_reason: "Red-to-green Chrome regression verified release of the child watch, no hidden request or paint, retained branch and cursor, and one catch-up. Pushed and reviewed at e69acee25 on #1091."
resolution: null
duplicate_of: null
---
Closing an outer Conversation activity disclosure leaves an already expanded child transcript following in the background. Suspend child reads and watches while any enclosing disclosure is closed. Retain nested open state and resume at the saved cursor when the activity is reopened. Pin with the existing Chrome conversation fixture.
