---
type: is
id: is-01m8skpj7cgn1708rgy6an6djc
title: "Phase 2: close each expected difference as its fdu item ships"
kind: feature
status: open
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: null
labels: []
dependencies:
  - type: blocks
    target: is-01m8skpjqyjskcaj0bbpbkxse0
parent_id: is-01m8skp2883hjbds8e41zaknj1
hold: null
hold_until: null
created_at: 2026-12-01T20:10:53.035Z
updated_at: 2026-12-02T00:31:24.111Z
started_at: 2026-12-01T23:10:54.345Z
---
Phase 2 of docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md. Each step starts when its fdu item is released; each fdu bump moves the extra, uv.lock, the uv.toml exclude-newer-package entry while the release is younger than the cool-off, vendor/fdu, and the Audited First-Party Exceptions row in one commit, removes the entries the release closes, and lets the strict per-command check fail on any entry that now passes. Steps: the node budget (Q16, fdu-g27f) for the rollup; G14 (rules above a served subdirectory, a known difference until then); cost items, each a benchmark rerun, with code only where the provider can ask fdu for less: G15 (one groups view in place of a summary per preset), U4's maintained keys (Q15: canonical keys, logical keys only if their measured cardinality is bounded; review B5 on #1003), G37 (prioritize depth), A3, A4 to A6, pinned pages, the report maximum (Q10). U3's strict fix, U4's view level, G11, and U9 are in Phase 1's gate (fdu Q24).
