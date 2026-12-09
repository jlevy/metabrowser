---
type: is
id: is-01m9c29cq79cnx104jmnchc69k
title: "macOS 0.1.0 unnotarized alpha release: end-to-end CI test and unnotarized install docs"
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
hold: null
hold_until: null
review: null
created_at: 2026-12-09T00:12:09.831Z
updated_at: 2026-12-09T08:19:29.040Z
started_at: 2026-12-09T00:12:26.527Z
closed_at: 2026-12-09T08:19:29.040Z
close_reason: Published macos-v0.1.0 unnotarized alpha release from RELEASE_COMMIT 9be96cd397e149b15cfa91f532a1f4aef4b3b2fd (workflow run 48204031014, sha256:b2065e5ed4c09c1e6ea5f56fecd9303aee3fd129869e2e588265fa7ebadf6200). Post-publish make macos-check-release BUILT=ci ALLOW_UNNOTARIZED_ALPHA=1 passed; Latest release remains v0.17.0.
resolution: null
duplicate_of: null
---
Execute the first end-to-end macOS 0.1.0 alpha release via .github/workflows/macos-release.yml with signing/notarization explicitly stubbed (MACOS_RELEASE_SIGNING_MODE=unsigned-alpha), verify the downloaded draft and build provenance attestation via check-release.sh NOTARIZE=0, fold apps/macos/changelog.d/mb-hyd4.md into apps/macos/release-notes/0.1.0.md, and document how users verify and open unnotarized alpha builds on macOS 26.

## Notes

Draft macos-v0.1.0 built and verified from RELEASE_COMMIT 9be96cd397e149b15cfa91f532a1f4aef4b3b2fd (workflow run 48204031014). Image sha256:b2065e5ed4c09c1e6ea5f56fecd9303aee3fd129869e2e588265fa7ebadf6200. Verified with make macos-check-release TAG=macos-v0.1.0 BUILT=ci ALLOW_UNNOTARIZED_ALPHA=1 (checksum, GitHub digests, build provenance attestation, DMG contents, published icon, arm64 slice, hardened runtime). Ready for owner approval to publish draft (--draft=false --latest=false).
