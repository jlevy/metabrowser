---
type: is
id: is-01mazsqkqes6cxj0e0b1k4tfjb
title: Configurable .fontset.yml fontsets, uniform local font cache (6 curated fontsets), metab font CLI, and Playground round-trip
kind: feature
status: closed
priority: 2
version: 23
spec_path: docs/project/specs/active/plan-2026-12-28-font-themes-and-cache.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1283
    at: 2026-12-29T06:12:58.841Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1284
    at: 2026-12-29T06:12:58.842Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1286
    at: 2026-12-29T06:12:58.842Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1287
    at: 2026-12-29T06:12:58.842Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1294
    at: 2026-12-29T16:38:28.996Z
delegate: antigravity-dd271e75@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01mazy7yefmckds6hkx4cw2ns0
  - is-01mazy7zk3kjcw05mth8hwvy12
  - is-01mazy80wjg6jqf7gphcvqbfy8
  - is-01mazy822qx0y6tzz81w1djx19
  - is-01mazy83q0rbxwvkt20rgtg8d6
  - is-01mazy84x6z7b41fhxha7v7g52
  - is-01mb1xrdpwqyhdzx1zh2hnqksg
  - is-01mb1xrfe0xstz61hx0g9wt6fn
  - is-01mb1xrh9fphvd7rnqfanq5h2m
  - is-01mb1y1thrp90ss4nh112nej9m
  - is-01mb463cxshsjn9g4me3c538vz
  - is-01mb5mx1j4gcp41kp3w9hbg0qc
hold: null
hold_until: null
review: null
created_at: 2026-12-29T02:23:09.036Z
updated_at: 2026-12-31T08:54:10.755Z
started_at: 2026-12-29T03:41:58.351Z
closed_at: 2026-12-30T00:09:43.045Z
close_reason: "Merged stack #1285 (PRs #1283, #1284, #1286, #1287, #1294) into main at c3c8660 with Public as default fontset"
resolution: null
duplicate_of: null
---
Finalized plan spec at artifact plan-2026-12-28-font-themes-and-cache.md: composable FontsetSpec + SoftSchema .fontset.yml (and .fontset.json) ready for future Theme composition (colors/chrome), uniform local cache for both Clean and Noto (System as sole zero-network fallback), zero SHA-256 ceremony in authored .fontset.yml files with automatic internal content-addressed blobs under application_cache()/fonts/blobs/<sha256>.woff2, Google Fonts CSS2 + direct CDN .woff2 pull, 4-verb metab font CLI (list, pull, validate, remove), /api/fonts/* routes, and Playground Copy/Import/Save .fontset.yml round-trip.

## Notes

Spec finalized in docs/project/specs/active/plan-2026-12-28-font-themes-and-cache.md: three curated themes (clean default unchanged, system, noto with Noto Sans + Noto Serif + Google Sans Code ss01 single-story g), composable FontsetSpec + .fontset.yml/.fontset.json, hash-free YAML with content-addressed fonts/blobs/<sha256>.woff2, live-editable fonts/installed/<id>.fontset.yml with automatic mtime/etag reload & sources_digest re-pull, metab font CLI, standalone + macOS setup provisioning, full legacy migration map, and Playground round-trip.
