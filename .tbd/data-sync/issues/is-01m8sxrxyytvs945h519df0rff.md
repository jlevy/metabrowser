---
type: is
id: is-01m8sxrxyytvs945h519df0rff
title: An inventory error answers a typed 503, not 500 (port claude/mb-groundwork-5-typed-503)
kind: task
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies:
  - type: blocks
    target: is-01m8skph5xngnkcrrm5z4q9xqd
parent_id: is-01m8skpf742kp874gwbn3yf6qf
hold: null
hold_until: null
created_at: 2026-12-01T23:06:56.350Z
updated_at: 2026-12-02T00:18:21.835Z
started_at: 2026-12-01T23:10:54.350Z
---
Plan step 0.1. Port claude/mb-groundwork-5-typed-503 (614d4eff2) onto main with its changelog fragment, golden tests/golden/cli-api-inventory-moved.txt, and docs: one server handler for InventoryContractError answers 503 with inventory_version_moved (Retry-After) or inventory_unavailable (no Retry-After); /api/events sends fs.resync_required with the code instead of crashing its relay; metab --walk stops with the code. Fixes a 500 on main (server.py registers handlers only for QueryWorkLimitError and UnsupportedSourceCapabilityError) and gives Phase 1 its answer for a failed fdu root (plan section A Failed Root). Adds none of #976's other outcomes, no re-probe hint, no browser retry machine. Review A7 on #1003.

## Notes

Draft PR https://github.com/jlevy/metabrowser/pull/1006 (branch claude/mb-fdu-p0-1-typed-503, head fb575a330). CI green at that head. Awaiting review; close on merge.
