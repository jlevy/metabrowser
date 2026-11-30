---
type: is
id: is-01m8nkvxqgrq37t8tx5cn5tcv0
title: Render valid YAML timestamps in structured Values
kind: bug
status: in_progress
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/978
    at: 2026-11-30T07:07:13.198Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
child_order_hints:
  - is-01m8nmtq2exzwggf7cp2w1vm8v
hold: null
hold_until: null
created_at: 2026-11-30T06:56:50.928Z
updated_at: 2026-11-30T07:13:39.916Z
started_at: 2026-11-30T06:57:34.225Z
---
Confirmed on the released UI path for a Markdown document with a valid unquoted ISO date. The YAML resolver recognizes a timestamp, but the ordered structured projection rejects it. Support valid dates and timestamps in YAML Values and Tree while retaining authored spelling and byte ranges. Keep invalid timestamps, unknown tags, and typed mapping keys refused. Verify both embedded Markdown and standalone YAML with synthetic cases.
