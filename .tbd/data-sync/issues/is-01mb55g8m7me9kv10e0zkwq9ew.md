---
type: is
id: is-01mb55g8m7me9kv10e0zkwq9ew
title: "Owner setup O4: create dedicated CI Developer ID cert and App Store Connect API key and add 6 secrets to macos-release"
kind: task
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
labels: []
dependencies:
  - type: blocks
    target: is-01m9c2gk9mpzvqm4pj429c3e3r
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
review: null
created_at: 2026-12-31T04:25:03.366Z
updated_at: 2026-12-31T05:37:46.607Z
closed_at: 2026-12-31T05:37:46.607Z
close_reason: "Owner configured all 6 environment secrets in macos-release on 2026-12-30 (verified secret names via gh api: MACOS_SIGN_IDENTITY, MACOS_CERT_P12_BASE64, MACOS_CERT_P12_PASSWORD, APPLE_API_KEY_P8, APPLE_API_KEY_ID, APPLE_API_ISSUER)."
resolution: null
duplicate_of: null
---
As Account Holder: create a second G2 Developer ID Application certificate dedicated to CI (CSR outside the release keychain, exported as .p12 with strong password) and a second Developer-role App Store Connect Team API key dedicated to CI so local and CI credentials can be revoked independently. Add all 6 environment secrets to the macos-release GitHub Environment (MACOS_SIGN_IDENTITY, MACOS_CERT_P12_BASE64, MACOS_CERT_P12_PASSWORD, APPLE_API_KEY_P8, APPLE_API_KEY_ID, APPLE_API_ISSUER), then delete the CI cert, .p12, and .p8 from the Mac. (Environment reviewer/bypass/tag rules are already configured.)
