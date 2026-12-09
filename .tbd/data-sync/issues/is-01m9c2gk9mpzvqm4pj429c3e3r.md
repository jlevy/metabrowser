---
type: is
id: is-01m9c2gk9mpzvqm4pj429c3e3r
title: "macOS 0.2.0 notarized release: enable Developer ID signing and notarization in CI"
kind: task
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
labels: []
dependencies: []
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
created_at: 2026-12-09T00:16:05.939Z
updated_at: 2026-12-09T00:16:05.939Z
---
Follow-up after the 0.1.0 unnotarized alpha end-to-end test (mb-hijo). Once the owner completes O4 (macos-release GitHub Environment + Apple Developer ID .p12 and App Store Connect API key secrets) and O5 (immutable releases + tag ruleset), flip MACOS_RELEASE_SIGNING_MODE from unsigned-alpha to notarized in .github/workflows/macos-release.yml, bump apps/macos/VERSION to 0.2.0, remove the unnotarized alpha warning from 0.2.0 release notes, and verify macos-v0.2.0 with strict NOTARIZE=1 make macos-check-release BUILT=ci.
