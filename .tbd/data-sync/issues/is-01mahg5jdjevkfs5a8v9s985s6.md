---
type: is
id: is-01mahg5jdjevkfs5a8v9s985s6
title: Collapse unreleased post-v0.18.0 CATALOG_SCHEMA bumps (v6-v8) into one release schema and enforce no-unreleased-migrations rule
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-23T13:06:38.642Z
updated_at: 2026-12-27T15:40:14.246Z
---
v0.18.0 shipped at CATALOG_SCHEMA = 5. Consolidate all unreleased intermediate schema bumps added since v0.18.0 (v6 pulls_fts/scalar columns, v7 repo_metadata, v8 commit_attributions/contributor_profiles, plus any relational Phase 4 issues tables) into a single CATALOG_SCHEMA = 6 migration from released v1/v3/v4/v5 catalogs (and move single-row non-relational snapshots like repo_metadata into repo_ops if simpler), eliminating superfluous unreleased intermediate migrations and tests. Document the rule (no intermediate schema bumps/migrations for unreleased work between releases; prefer repo_ops + ProviderBlobStore for non-relational per-repo snapshots) in docs/project/architecture/arch-plugin-github.md.
