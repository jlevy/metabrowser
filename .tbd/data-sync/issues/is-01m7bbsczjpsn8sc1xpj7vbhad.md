---
type: is
id: is-01m7bbsczjpsn8sc1xpj7vbhad
title: "fdu: read File Rollup registry schema 5 (chroma_ratio) after #404"
kind: task
status: closed
priority: 3
version: 7
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels:
  - upstream
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
review: null
created_at: 2026-11-13T21:07:33.489Z
updated_at: 2026-12-27T15:40:38.026Z
closed_at: 2026-12-27T15:40:38.026Z
close_reason: "Superseded by rebuild epic mb-14ro (plan-2026-12-01-swappable-inventory-backend-on-fdu.md) and upstream jlevy/fdu #223/#228; independent Python/host/browser defects reparented to mb-8127."
resolution: null
duplicate_of: null
---
Follow-up from #404 (TypeScript yellow, mb-0avy): the File Rollup registry schema moved from 4 to 5 for the new optional `chroma_ratio` field (a per-family chroma share, 0 to 1, that requires a `deviation`).

fdu implements the same format: `crates/fdu-core/src/classify/file_rollup_manifest.rs` accepts `SCHEMA_VERSIONS: [3, 4]` and refuses others, so it will refuse a schema-5 registry, as the format's Evolution contract intends. fdu's vendored `rules/file-types.toml` is unaffected until it adopts schema 5.

Done when fdu reads schema 5, including `chroma_ratio`, in its own repository (not this one).

## Notes

Standalone: the work is in the fdu repository.
