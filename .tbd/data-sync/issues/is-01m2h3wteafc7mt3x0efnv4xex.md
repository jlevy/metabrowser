---
type: is
id: is-01m2h3wteafc7mt3x0efnv4xex
title: "Hosted review Phase 5: issue and timeline model, cache, and views"
kind: feature
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/archive/plan-2026-08-27-github-provider-and-pull-requests.md
labels: []
dependencies: []
parent_id: is-01kzs5m38dz1egphfwf30c8h7n
review: null
created_at: 2026-09-14T23:26:34.435Z
updated_at: 2026-12-19T16:06:24.492Z
closed_at: 2026-12-19T16:06:24.492Z
close_reason: Superseded by mb-6xlj Phases 4-5 (mb-07ky and mb-vwkd) in docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md over unified WAL catalog.sqlite3 and ProviderBlobStore.
resolution: null
duplicate_of: null
---
Extend the provider-neutral hosted-review registry with Issue, IssueComment, and TimelineEvent contracts, bounded indexes and selected bundles, and plugin-owned issue views, with GitHub as the first adapter. Decide whether the primary issue artifact uses SoftSchema frontmatter-md from the consumed-values/body split. Reuse snapshot, completeness, freshness, pagination, rate-limit, auth, and untrusted-content contracts. This remains outside v0.11.

## Notes

2026-09-30: deferred; this later work assumes the provider store retired by the thin-mirror plan. Re-plan before starting.
