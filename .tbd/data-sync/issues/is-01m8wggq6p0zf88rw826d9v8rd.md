---
type: is
id: is-01m8wggq6p0zf88rw826d9v8rd
title: Bound shell index and source status waits through shared operations
kind: bug
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1024
    at: 2026-12-02T23:43:09.362Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-02T23:12:59.092Z
updated_at: 2026-12-02T23:43:09.363Z
started_at: 2026-12-02T23:13:00.020Z
---
The index-progress status poll retains its in-flight guard if one response never settles. A production-function replay starts one request and refuses the next poll while the first is unresolved. Source freshness has related owned polling and admission waits. Bound small status operations through the shared lifecycle, keeping root enumeration, shared imports, and live streams in their distinct lifecycles. Demonstrate deadline, owner disposal, another poll or retry, and existing status rendering without expanding the startup load budget.
