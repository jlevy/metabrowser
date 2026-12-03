---
type: is
id: is-01m2h7h50h2y8hhhq7x7f1zcmd
title: "GitHub Phase 3B: directly addressed PR bundle and selected refs"
kind: feature
status: closed
priority: 1
version: 21
spec_path: docs/project/specs/archive/plan-2026-08-27-github-provider-and-pull-requests.md
delegate: claude-code@spud10.local
labels:
  - release:v0.12.0
dependencies:
  - type: blocks
    target: is-01m2h7hrjfx06hzpr7ptz7k9wn
  - type: blocks
    target: is-01m2h7hrjt6yzb16neh8g2zvsd
  - type: blocks
    target: is-01m2kw2c5sak3agfksaqecefa5
parent_id: is-01m2h3vtmk6apasv27t6ygrrxf
hold: null
hold_until: null
created_at: 2026-09-15T00:30:06.351Z
updated_at: 2026-12-03T08:07:51.283Z
started_at: 2026-09-16T21:10:44.896Z
closed_at: 2026-09-23T07:37:16.283Z
close_reason: "Superseded 2026-09-23 by the thin-mirror plan (docs/project/specs/active/plan-2026-09-23-v012-thin-mirror.md, PR #227; epic mb-hall), per the user's decisions. Replacement: mb-nkmq (PR data via gh runner and JSON records); the token broker, askpass bridge, provider snapshot store, adapter registry, binding and rebind are retired."
resolution: null
duplicate_of: null
---
Hydrate one directly addressed PR without requiring an index or managed checkout. Publish the enforced ChangeRequest bundle and bounded comments, reviews, threads, checks, statuses, retrievals, and manifests into the shared repository/auth-scoped provider mirror. Ask mb-jlon to fetch only selected base, head, and optional merge OIDs into the shared store when content is requested. Name the provider-declared credential-free HTTPS source for every object, including forks and, when a fork is deleted, the base repository's refs/pull/<n>/head and refs/pull/<n>/merge, and pass a GitFetchCredentialLease handle whose authorization-context key equals that of the observation that recorded the full OIDs, with every declared source in its allowlist; a fetch deferred until content is requested may use a later session's lease for the same key. Verify objects against that observation and keep local availability separate. Prove GH_TOKEN-only private-style acquisition with ambient Git auth disabled, reuse across URL sources and attached clones, no ambient-principal fallback, external gh auth switch isolation, lease expiry/revocation/broker-loss/cancellation behavior, fork and deleted-fork sources, secret-free diagnostics, partial and not-found states, last-complete fallback, and offline inspection.
