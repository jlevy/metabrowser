---
type: is
id: is-01mb55g444zp693wm2ydg21rxh
title: "macOS release scripts: fix CI ephemeral keychain auto-lock race, login-keychain lookup, ONLINE=1 preflight, and DMG zlib measurement"
kind: bug
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1357
    at: 2026-12-31T05:28:22.145Z
delegate: antigravity-1a0b3e4c@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb55g6fv8mndwbxvsyjv6ytc
  - type: blocks
    target: is-01m9c2gk9mpzvqm4pj429c3e3r
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
hold: null
hold_until: null
review: null
created_at: 2026-12-31T04:24:58.754Z
updated_at: 2026-12-31T07:34:17.521Z
started_at: 2026-12-31T04:26:49.601Z
closed_at: 2026-12-31T07:34:17.521Z
close_reason: "Merged PR #1357 into main (4237c581a)."
resolution: null
duplicate_of: null
---
Fix four gaps found before the first notarized CI release: (1) ci-keychain.sh sets a 900s idle lock on the ephemeral CI keychain even though app notarization can wait up to 30m before make-dmg.sh signs the DMG — split persistent-keychain vs ephemeral CI keychain contract structurally in ci-keychain.sh, signing-lib.sh, check-signing.sh, and ci-release-build.sh; (2) signing-lib.sh calls 'security login-keychain -d user' which exits 1 on macOS 26 and silently suppresses the login-keychain identity warning — fix to 'security login-keychain'; (3) ci-release-build.sh in notarized mode does not pass ONLINE=1 to release.sh so misconfigured App Store Connect API secrets fail only after compiling Swift; (4) measure hdiutil default vs zlib-level=9 on macOS and record the result in make-dmg.sh (closing the leftover item from mb-4hwg). Reconcile publishing plan, README, dev-publishing, and TODO.md for 0.3.0.
