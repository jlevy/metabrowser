---
type: is
id: is-01m9c2gk9mpzvqm4pj429c3e3r
title: "macOS 0.3.0 notarized release: enable Developer ID signing and notarization in CI"
kind: task
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
delegate: antigravity-1a0b3e4c@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb55ga8hj3200yjawed2rbxf
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
hold: null
hold_until: null
review: null
created_at: 2026-12-09T00:16:05.939Z
updated_at: 2026-12-31T16:45:06.795Z
started_at: 2026-12-31T07:34:18.039Z
closed_at: 2026-12-31T16:45:06.795Z
close_reason: |-
  Shipped Developer ID signed, Apple notarized, stapled, and immutable GitHub Release macos-v0.3.1 (superseding unpublished macos-v0.3.0) paired with newly published CLI v0.20.0. Evidence:
  - CLI v0.20.0: commit 0293639f57b6726728b753018ba770af713eecee (PR #1376), publish.yml run 52992070262 succeeded, PyPI metabrowser==0.20.0 live and passed devtools.check_app_contract qualify --require-published, GitHub Release https://github.com/jlevy/metabrowser/releases/tag/v0.20.0 (Latest).
  - CI VM syspolicy_check fix: PR #1370 (16d2762ec), live-verified on macos-26 in run 52940241235.
  - macOS macos-v0.3.1: commit 5dc3d29fc670be325069c67dae7e8ad63b63a3a5 (PR #1377), macos-release.yml run 52997857071 succeeded automatically with zero UI approval.
  - Apple notary records: Metabrowser.zip submission c9878817-e461-4e24-841c-ee0b4502fa55 Accepted (0 errors, 0 warnings); Metabrowser-0.3.1-arm64.dmg submission a5336734-0094-46e6-b2af-ad1bdc1d2928 Accepted (0 errors, 0 warnings).
  - Image SHA-256: 5bd9019c1d28dd90bcb3348074b76adb3ad333ef93c17ca25342e9cea888147b.
  - Physical-Mac make macos-check-release TAG=macos-v0.3.1 BUILT=ci EXPECTED_TEAM_ID=XXV69482C5 PASSED both as draft and after publishing (--draft=false --latest=false), verifying full XProtect syspolicy_check distribution, spctl, stapled tickets, codesign --check-notarization, GitHub build provenance attestation, immutable release attestation, and Latest remaining v0.20.0.
  - Public release: https://github.com/jlevy/metabrowser/releases/tag/macos-v0.3.1
resolution: null
duplicate_of: null
---
Ship the first Developer ID signed and Apple notarized macOS app release (macos-v0.3.0) through .github/workflows/macos-release.yml (0.1.0 and 0.2.0 shipped unsigned under MACOS_RELEASE_SIGNING_MODE=unsigned-alpha). Prerequisites: O5 protections and O4 environment rules (mb-o68b, done), script hardening (mb-hsg4), owner O1-O3 local setup and untagged rehearsal (mb-6hsz), and owner O4 CI secrets (mb-22t3). Decide CLI floor coupling (v0.20.0 vs 0.19.0), flip MACOS_RELEASE_SIGNING_MODE=notarized, bump apps/macos/VERSION to 0.3.0, fold apps/macos/changelog.d/ into apps/macos/release-notes/0.3.0.md without unnotarized alpha workarounds, update docs/guide-installation.md, tag macos-v0.3.0, verify with strict NOTARIZE=1 make macos-check-release BUILT=ci EXPECTED_TEAM_ID=XXV69482C5 (+ LAUNCH=1 and O8), and publish with --draft=false --latest=false.

## Notes

2026-12-31 progress:
- Removed manual reviewer gate on macos-release env (fully automated on macos-v* tags, matching pypi).
- Tagged macos-v0.3.0 at b86966aa5 (run 52936529311): check + test + ephemeral keychain + ONLINE=1 notarytool auth + swift release build + Developer ID Application codesign all PASSED automatically; failed at syspolicy_check notary-submission with GitHub macos-26 VM Internal Xprotect Error (no XProtect payload in virtualized runner; confirmed 0 XProtect errors on physical Mac).
- Fixed syspolicy_check fail-closed in PR #1370 (merged to main at 16d2762ec) with live macos-26 CI probes in run 52940241235 confirming Internal Xprotect Error handling and spctl works on macos-26.
- Blocked on release-sequence decision: PR #1356 (06b21e541) landed right after macos-v0.3.0, adding metab font pull --all --builtins-only and METABROWSER_OFFLINE, raising MetabRequirement.minimumRelease to [0, 20, 0] with isReleased = false, and adding devtools.check_app_contract qualify --require-published to macos-release.yml. Ready to either (1) publish CLI v0.20.0 first then macos-v0.3.1 requiring 0.20.0, or (2) ship macos-v0.3.1 against 0.19.0 if the user chooses to defer the 0.20.0 contract floor.
