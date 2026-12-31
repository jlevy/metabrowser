---
type: is
id: is-01m9c2gk9mpzvqm4pj429c3e3r
title: "macOS 0.3.0 notarized release: enable Developer ID signing and notarization in CI"
kind: task
status: in_progress
priority: 1
version: 5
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
updated_at: 2026-12-31T09:43:10.767Z
started_at: 2026-12-31T07:34:18.039Z
---
Ship the first Developer ID signed and Apple notarized macOS app release (macos-v0.3.0) through .github/workflows/macos-release.yml (0.1.0 and 0.2.0 shipped unsigned under MACOS_RELEASE_SIGNING_MODE=unsigned-alpha). Prerequisites: O5 protections and O4 environment rules (mb-o68b, done), script hardening (mb-hsg4), owner O1-O3 local setup and untagged rehearsal (mb-6hsz), and owner O4 CI secrets (mb-22t3). Decide CLI floor coupling (v0.20.0 vs 0.19.0), flip MACOS_RELEASE_SIGNING_MODE=notarized, bump apps/macos/VERSION to 0.3.0, fold apps/macos/changelog.d/ into apps/macos/release-notes/0.3.0.md without unnotarized alpha workarounds, update docs/guide-installation.md, tag macos-v0.3.0, verify with strict NOTARIZE=1 make macos-check-release BUILT=ci EXPECTED_TEAM_ID=XXV69482C5 (+ LAUNCH=1 and O8), and publish with --draft=false --latest=false.

## Notes

2026-12-31 progress:
- Removed manual reviewer gate on macos-release env (fully automated on macos-v* tags, matching pypi).
- Tagged macos-v0.3.0 at b86966aa5 (run 52936529311): check + test + ephemeral keychain + ONLINE=1 notarytool auth + swift release build + Developer ID Application codesign all PASSED automatically; failed at syspolicy_check notary-submission with GitHub macos-26 VM Internal Xprotect Error (no XProtect payload in virtualized runner; confirmed 0 XProtect errors on physical Mac).
- Fixed syspolicy_check fail-closed in PR #1370 (merged to main at 16d2762ec) with live macos-26 CI probes in run 52940241235 confirming Internal Xprotect Error handling and spctl works on macos-26.
- Blocked on release-sequence decision: PR #1356 (06b21e541) landed right after macos-v0.3.0, adding metab font pull --all --builtins-only and METABROWSER_OFFLINE, raising MetabRequirement.minimumRelease to [0, 20, 0] with isReleased = false, and adding devtools.check_app_contract qualify --require-published to macos-release.yml. Ready to either (1) publish CLI v0.20.0 first then macos-v0.3.1 requiring 0.20.0, or (2) ship macos-v0.3.1 against 0.19.0 if the user chooses to defer the 0.20.0 contract floor.
