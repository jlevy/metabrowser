---
type: is
id: is-01mb55g6fv8mndwbxvsyjv6ytc
title: "Owner setup O1-O3: move Developer ID identity to release keychain, store notary profile, and run untagged local notarization rehearsal"
kind: task
status: deferred
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
labels: []
dependencies: []
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
created_at: 2026-12-31T04:25:01.177Z
updated_at: 2026-12-31T07:24:17.834Z
---
After Apple Developer renewal activates and agreements are accepted on developer.apple.com and appstoreconnect.apple.com: (O1) export Developer ID Application: Joshua Levy (XXV69482C5) (valid through Dec 2029) from login.keychain-db to an offline .p12 backup, import into ~/Library/Keychains/metabrowser-release.keychain-db with -x (non-extractable), verify lock settings (-l -u -t 900) and export refusal, and delete from login.keychain-db; (O2/O3) create a Developer-role App Store Connect Team API key, store metabrowser-notary profile in the release keychain, delete .p8, and verify with ONLINE=1 make macos-signing-check; run one untagged local make macos-release rehearsal to confirm all Apple checks (syspolicy_check, both notarytool submissions and logs, stapler, spctl, codesign --check-notarization) before spending a macos-v0.3.0 tag.

## Notes

Deferred per owner (2026-12-30): going straight to CI notarization on macos-v0.3.0 with the 6 macos-release secrets.
