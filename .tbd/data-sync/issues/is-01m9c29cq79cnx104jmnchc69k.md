---
type: is
id: is-01m9c29cq79cnx104jmnchc69k
title: "macOS 0.1.0 unnotarized alpha release: end-to-end CI test and unnotarized install docs"
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
hold: null
hold_until: null
created_at: 2026-12-09T00:12:09.831Z
updated_at: 2026-12-09T00:16:00.941Z
started_at: 2026-12-09T00:12:26.527Z
---
Execute the first end-to-end macOS 0.1.0 alpha release via .github/workflows/macos-release.yml with signing/notarization explicitly stubbed (MACOS_RELEASE_SIGNING_MODE=unsigned-alpha), verify the downloaded draft and build provenance attestation via check-release.sh NOTARIZE=0, fold apps/macos/changelog.d/mb-hyd4.md into apps/macos/release-notes/0.1.0.md, and document how users verify and open unnotarized alpha builds on macOS 26.
