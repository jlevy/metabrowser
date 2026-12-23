---
type: is
id: is-01mah8ge5f07dqz4qy7qvbp43f
title: Systematic GitHub user normalization and repo email-to-user mapping setting
kind: feature
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
created_at: 2026-12-23T10:52:46.126Z
updated_at: 2026-12-23T10:52:46.126Z
---
Normalize Git commit authors to canonical GitHub users systematically across all surfaces (Overview Repository Pulse, Activity feed & KPIs, Contributors directory & profiles, Commits, and /api/updates). Add a validated user/repo customization setting (e.g. in config.yml / ApplicationConfig or per-repo override) allowing historic/unverified Git commit emails (where GitHub GraphQL Commit.author.user returns null) to be mapped to a GitHub login, and apply both automatic commit_attributions and configured overrides consistently end to end without leaking raw emails on public wire payloads.
