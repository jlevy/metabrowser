---
type: is
id: is-01m93nx9rbetmyrh69jmcvtq32
title: Invalidate cached Claude session lineage when discovery changes it
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-05T18:34:16.021Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8zrhqt5s777dp7hncqt2vag
hold: null
hold_until: null
created_at: 2026-12-05T18:01:55.207Z
updated_at: 2026-12-05T18:34:16.024Z
started_at: 2026-12-05T18:02:32.452Z
---
Retain current authoritative parent and child relationships when a Claude sidecar changes or a child arrives without an append to the parent transcript. Cover warm and persisted catalog reuse with synthetic fixtures.
