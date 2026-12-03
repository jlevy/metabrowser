---
type: is
id: is-01m2kvemzp183vrykz849c0s5a
title: "Provider resources: neutral artifact publication and cache port"
kind: feature
status: closed
priority: 1
version: 14
spec_path: docs/project/specs/archive/plan-2026-08-27-github-provider-and-pull-requests.md
delegate: claude-code@spud10.local
labels:
  - provider-resources
  - release:v0.12.0
dependencies:
  - type: blocks
    target: is-01m2ktnwpapx26rybv4w3pbshk
  - type: blocks
    target: is-01m2h9jm62mjccx6x3bx0nct2a
  - type: blocks
    target: is-01m2kw2bvjj5kcsczkz40cmhqx
parent_id: is-01m10xd666fefs5z7ft5m58zj0
hold: null
hold_until: null
created_at: 2026-09-16T00:56:44.789Z
updated_at: 2026-12-03T08:07:51.283Z
started_at: 2026-09-16T21:10:44.871Z
closed_at: 2026-09-23T07:37:14.167Z
close_reason: "Superseded 2026-09-23 by the thin-mirror plan (docs/project/specs/active/plan-2026-09-23-v012-thin-mirror.md, PR #227; epic mb-hall), per the user's decisions. Replacement: mb-nkmq (PR data via gh runner and JSON records); the token broker, askpass bridge, provider snapshot store, adapter registry, binding and rebind are retired."
resolution: null
duplicate_of: null
---
Before provider storage becomes durable, move the remaining content-neutral provider identity and publication ownership from hosted_review into provider_resources; AuthorizationContextRef and authorization_context_key already moved there in mb-jlon. Incorporate the reviewed Phase 0D source-based ProviderBinding and separate local Git object availability. Define ProviderResourceStorePort with repository-scoped stage, publish, current/last-complete, lease, and reclaim methods; inject it through trusted lifecycle registration without exposing paths. Keep domain records and views in domain plugins. Prove unrelated plugin families and multiple source attachments reuse one stable provider repository.
