---
type: is
id: is-01mah8ge5f07dqz4qy7qvbp43f
title: Systematic GitHub user normalization and repo email-to-user mapping setting
kind: feature
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mah8gf2wy0czttvn6qerrn9j
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:52:46.126Z
updated_at: 2026-12-24T21:53:05.506Z
started_at: 2026-12-23T18:56:38.506Z
closed_at: 2026-12-24T21:53:05.506Z
close_reason: "Merged to main via Formal Stack #1147 PR #1163 (7af4e7a97)"
resolution: null
duplicate_of: null
---
Normalize Git commit authors to canonical GitHub users systematically across Overview (Top Contributors, latest commit, fallback recent activity), Activity (feed, expanded clumped commit rows with mb.actorIdentity, merged KPI contributor counts), Contributors, Commits (git/history.py & git/detail.py emitting opaque git:<12-hex> contributor_id joined in git-panel.js), and /api/updates. Add validated optional contributor_aliases ({global: {email: login}, repos: {owner/repo: {email: login}}}) to ApplicationConfig (config.yml / application-config-v1.schema.yaml, bounded within CONFIG_MAX_BYTES = 16 KiB) with SHA-256 hashing in memory so raw personal emails NEVER leak onto HTTP wire payloads, SQLite rows, or logs (precedence: repo alias > global alias > verified commit_attributions > local Git; include in ETag invalidation and profile fetch batches).
