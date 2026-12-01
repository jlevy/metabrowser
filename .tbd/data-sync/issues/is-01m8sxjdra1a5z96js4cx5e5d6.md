---
type: is
id: is-01m8sxjdra1a5z96js4cx5e5d6
title: "PR #1003 A3: The other type group's symlinks have no fdu item and no decision"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:23.146Z
updated_at: 2026-12-01T23:15:17.927Z
started_at: 2026-12-01T23:03:35.615Z
closed_at: 2026-12-01T23:15:17.926Z
close_reason: "A3: fixed in `b506e5f46` per maintainer decision 2: type groups classify files only, and Group by type lists the symlinks the filter keeps in a group of their own, with its own count. This is Phase 0 step 0.4 (`mb-pxgs`), so both providers agree before the shared corpus runs; under fdu the symlinks' group is `kinds = [symlink]` (U3's strict half). The map and the projections table say so."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A3, severity Medium. contract.py:990-991; python_inventory.py:2599-2605; plan:197, :237, :383-386. Fix per maintainer decision 2: type groups classify files only, symlinks listed and counted on their own, a Phase 0 step.
