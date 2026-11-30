---
type: is
id: is-01m8nkvxqgrq37t8tx5cn5tcv0
title: Render valid YAML timestamps in structured Values
kind: bug
status: in_progress
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
hold: null
hold_until: null
created_at: 2026-11-30T06:56:50.928Z
updated_at: 2026-11-30T07:02:37.905Z
started_at: 2026-11-30T06:57:34.225Z
---
Confirmed on the released UI path for a Markdown document with a valid unquoted ISO date. The YAML resolver recognizes a timestamp, but the ordered structured projection rejects it. Support valid dates and timestamps in YAML Values and Tree while retaining authored spelling and byte ranges. Keep invalid timestamps, unknown tags, and typed mapping keys refused. Verify both embedded Markdown and standalone YAML with synthetic cases.
