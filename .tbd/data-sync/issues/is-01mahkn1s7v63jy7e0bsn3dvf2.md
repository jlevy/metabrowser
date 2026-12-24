---
type: is
id: is-01mahkn1s7v63jy7e0bsn3dvf2
title: Offer an in-UI reset action calling /api/plugin/github/cache-clear on newer_cache and unknown_cache
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m87ky2a36j5yg4pf9827xxd6
review: null
created_at: 2026-12-23T14:07:31.619Z
updated_at: 2026-12-24T01:26:08.645Z
closed_at: 2026-12-24T01:26:08.645Z
close_reason: "Merged in Phase 2 formal stack #1176 (#1172, #1173, #1174, #1175) -> origin/main 07ba16f"
resolution: null
duplicate_of: null
---
Gap 4 from the 2026-12-23 Pulls newer_cache investigation.

- POST /api/plugin/github/cache-clear already exists, but no browser UI calls it; pulls-panel.js shows a useless Retry button on newer_cache/unknown_cache while the cache-clear CLI command stays buried in last_refresh.message.
- Replace the non-functional Retry action on newer_cache/unknown_cache with a real in-UI remedy (e.g., "Reset saved data" — avoiding "cache" per tests/test_reader_messages.py MECHANICS — calling POST /api/plugin/github/cache-clear and triggering a fresh fetch, paired with the Details disclosure and clear reader copy explaining upgrade vs reset).
- Ensure tests/test_reader_messages.py allowlists and UI goldens stay clean.
