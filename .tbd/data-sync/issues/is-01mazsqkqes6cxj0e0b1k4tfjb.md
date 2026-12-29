---
type: is
id: is-01mazsqkqes6cxj0e0b1k4tfjb
title: Configurable .fontset.yml fontsets, uniform local font cache (Clean + Noto), metab font CLI, and Playground round-trip
kind: feature
status: open
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-28-font-themes-and-cache.md
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-29T02:23:09.036Z
updated_at: 2026-12-29T02:32:01.897Z
---
Finalized plan spec at artifact plan-2026-12-28-font-themes-and-cache.md: composable FontsetSpec + SoftSchema .fontset.yml (and .fontset.json) ready for future Theme composition (colors/chrome), uniform local cache for both Clean and Noto (System as sole zero-network fallback), zero SHA-256 ceremony in authored .fontset.yml files with automatic internal content-addressed blobs under application_cache()/fonts/blobs/<sha256>.woff2, Google Fonts CSS2 + direct CDN .woff2 pull, 4-verb metab font CLI (list, pull, validate, remove), /api/fonts/* routes, and Playground Copy/Import/Save .fontset.yml round-trip.
