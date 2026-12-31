---
type: is
id: is-01m9c2gk9mpzvqm4pj429c3e3r
title: "macOS 0.3.0 notarized release: enable Developer ID signing and notarization in CI"
kind: task
status: in_progress
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
delegate: antigravity-1a0b3e4c@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb55ga8hj3200yjawed2rbxf
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
hold: null
hold_until: null
created_at: 2026-12-09T00:16:05.939Z
updated_at: 2026-12-31T07:34:18.041Z
started_at: 2026-12-31T07:34:18.039Z
---
Ship the first Developer ID signed and Apple notarized macOS app release (macos-v0.3.0) through .github/workflows/macos-release.yml (0.1.0 and 0.2.0 shipped unsigned under MACOS_RELEASE_SIGNING_MODE=unsigned-alpha). Prerequisites: O5 protections and O4 environment rules (mb-o68b, done), script hardening (mb-hsg4), owner O1-O3 local setup and untagged rehearsal (mb-6hsz), and owner O4 CI secrets (mb-22t3). Decide CLI floor coupling (v0.20.0 vs 0.19.0), flip MACOS_RELEASE_SIGNING_MODE=notarized, bump apps/macos/VERSION to 0.3.0, fold apps/macos/changelog.d/ into apps/macos/release-notes/0.3.0.md without unnotarized alpha workarounds, update docs/guide-installation.md, tag macos-v0.3.0, verify with strict NOTARIZE=1 make macos-check-release BUILT=ci EXPECTED_TEAM_ID=XXV69482C5 (+ LAUNCH=1 and O8), and publish with --draft=false --latest=false.
