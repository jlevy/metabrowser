---
type: is
id: is-01mah8q14ng7tvj4ytnstgyg43
title: Separate Releases into its own dedicated Activity section with tally and full list
kind: feature
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mah8q0173zdqan1zhskmyph8
  - type: blocks
    target: is-01mah8gf2wy0czttvn6qerrn9j
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:56:22.164Z
updated_at: 2026-12-24T21:53:04.706Z
started_at: 2026-12-23T18:15:56.113Z
closed_at: 2026-12-24T21:53:04.705Z
close_reason: "Merged to main via Formal Stack #1147 PR #1162 (d01547c6f)"
resolution: null
duplicate_of: null
---
Separate Releases from Branches and Tags into its own dedicated, first-class collapsible section in Activity (<h2 class='section-heading'> + .heading-tally, data-section='activity-releases', borderless on --bg) rendered for GitHub releases only (never impersonated by plain Git tags). Expand cached releases beyond repo_metadata.py's releases(first: 10) hard cap with cached paginated GET/POST /api/plugin/github/releases{-refresh} (offline GET, ProviderBlobStore releases.json) and inline 'Show all / Load more'. Unify .view-header latest-release link, Overview KPI, and Overview right-rail Release to open Activity at data-section='activity-releases' in place.
