---
type: is
id: is-01m78fvzzpbj5yemnpk3513vyz
title: Verify the three downstream plugins from their own environments
kind: task
status: closed
priority: 2
version: 10
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
assignee: null
delegate: null
labels: []
dependencies:
  - type: blocks
    target: is-01m78fw11hmhxr4skq16793f7t
parent_id: is-01m78ftefp9ks9100ebsm7sm29
hold: null
hold_until: null
review: null
created_at: 2026-11-12T18:21:09.493Z
updated_at: 2027-01-02T04:29:27.609Z
started_at: 2026-11-26T08:35:34.378Z
closed_at: 2027-01-02T04:29:27.607Z
close_reason: "Superseded: archiving plan-2026-11-12-plugin-sources.md and retiring PR stack #944-#949 in favor of a new end-to-end plan for separate trusted HTTP plugin backends."
resolution: null
duplicate_of: null
---
Phase 3 (plan: Implementation Plan, Phase 3; For Libraries That Ship a Plugin). The motivating domain plugin and the two downstream application plugins move to the current SDK version, import metabrowser_sdk, declare their log adapters with [[log_adapter]], and drop their exact Metabrowser pins (the plugin packages' metabrowser==0.12.0 and the library's browser extra), so the consumer workspace no longer locks a Metabrowser for their sake. Verified from their own environments under a uv tool install and in the app, and later as a trusted repository's plugins running confined: hooks, adapters, and assets, with --doctor clean. Code changes land in the plugins' own repositories; this bead tracks acceptance here.

## Notes

Rewritten 2026-11-26 with the plan's second revision (review against main); supersedes the 2026-11-12 body.

2026-11-28, verified against Metaproc main b115dc274: the real read-only target is GET /api/plugin/metaproc/charts. Its manifest still declares SDK 0.5 and its project pins Metabrowser 0.9.1. Prepare and verify a downstream locked SDK migration for installed CLI parity. Keep precise host SDK refusals and record actual consumer dependency resolution.
