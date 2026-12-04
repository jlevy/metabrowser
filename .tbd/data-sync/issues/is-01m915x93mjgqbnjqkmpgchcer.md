---
type: is
id: is-01m915x93mjgqbnjqkmpgchcer
title: Show the effective file limit and its setting command in the Files notice
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1083
    at: 2026-12-04T18:57:24.881Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m0k5xha8rmnc747e64g6a5wa
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:43:48.466Z
updated_at: 2026-12-04T19:15:13.595Z
started_at: 2026-12-04T18:43:49.939Z
closed_at: 2026-12-04T19:15:13.595Z
close_reason: "Both layers of formal stack #1084 merged as 280ed1419 after pinned tbd reviews and green exact CI. The configurable 1,000,000 default, settings docs/goldens, and concise effective-limit warning are on main."
resolution: null
duplicate_of: null
---
Replace the verbose capped file list notice with the reported effective limit and the shortest actionable CLI remedy. Keep its shared warning styling and a concise fallback if the route has no limit. Verify singular/plural and unconfigured versus configured values through production browserless rendering.
