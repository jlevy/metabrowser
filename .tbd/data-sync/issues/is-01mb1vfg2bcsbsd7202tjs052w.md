---
type: is
id: is-01mb1vfg2bcsbsd7202tjs052w
title: "Phase 1: Fix backend HTTP validators, structured node parse cache, pre-304 gzip scan, and sidekick gzip check"
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1vfk8456sq9pe2s2bekc9w
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
hold: null
hold_until: null
review: null
created_at: 2026-12-29T21:32:09.161Z
updated_at: 2026-12-29T23:49:35.147Z
started_at: 2026-12-29T21:36:07.859Z
closed_at: 2026-12-29T23:49:35.147Z
close_reason: "Implemented and verified in PR #1302 (25/25 CI checks green including Chrome, goldens, admitted-git, lint, demo, and macOS Xcode/WebKit)."
resolution: null
duplicate_of: null
---
Replace Cache-Control: no-store on immutable pull-rendered-diff and Git-pin /api/file and /raw with content-keyed validators; check If-None-Match before .gz logical_size in _api_file_impl; add parse cache and ETag/304 to structured?projection=nodes; make sidekick.py middleware_sends_gzip() honor delivery.gzip_wanted.
