---
type: is
id: is-01m8n7bdv07sy0000dabvd59gv
title: Browser retries the typed retryable 503 instead of showing a dead-end error
kind: bug
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/981
    at: 2026-11-30T08:21:10.738Z
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m7p4c19n2bybj7mna4qgwean
hold: null
hold_until: null
review: null
created_at: 2026-11-30T03:18:07.456Z
updated_at: 2026-12-27T15:40:37.423Z
started_at: 2026-11-30T04:44:31.509Z
closed_at: 2026-12-27T15:40:37.423Z
close_reason: "Superseded with closed parent epic mb-r75q (#498-#520 / stack #682 closed unmerged in favor of #1003 and plan-2026-12-01-swappable-inventory-backend-on-fdu.md)."
resolution: null
duplicate_of: null
---
Fdu swap stack 4c. loadTree (static/app.js ~1182-1199) shows 'Could not load files. Refresh the page to try again.' for any non-OK answer; nothing in static/ reads Retry-After or the inventory_version_moved / inventory_provider_failed codes. Add a bounded retry honoring Retry-After for transient codes and a clear terminal message, as a browserless state machine with a golden session and focused invariants (AGENTS.md parity rules).
