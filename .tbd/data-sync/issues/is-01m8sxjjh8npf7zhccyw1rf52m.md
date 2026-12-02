---
type: is
id: is-01m8sxjjh8npf7zhccyw1rf52m
title: "PR #1003 A13: The fdu bump list omits uv.toml"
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
created_at: 2026-12-01T23:03:28.040Z
updated_at: 2026-12-01T23:15:21.090Z
started_at: 2026-12-01T23:03:35.635Z
closed_at: 2026-12-01T23:15:21.089Z
close_reason: "A13: fixed in `b506e5f46`: 1.1 and every Phase 2 bump name `uv.toml`'s `[exclude-newer-package]` entry while the release is younger than the cool-off, and the Audited First-Party Exceptions row."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A13, severity Low. plan:366-368, 1.1; SUPPLY-CHAIN-SECURITY.md Audited First-Party Exceptions; uv.toml. Fix: add the exclude-newer-package entry and the exceptions row.
