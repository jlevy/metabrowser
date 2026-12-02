---
type: is
id: is-01m8pwgrmxc3bks0q02j72qq34
title: Require the latest published metab for the alpha macOS app
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/990
    at: 2026-11-30T21:12:48.061Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
created_at: 2026-11-30T18:47:16.891Z
updated_at: 2026-11-30T21:29:48.604Z
started_at: 2026-11-30T18:49:28.840Z
closed_at: 2026-11-30T21:29:48.604Z
close_reason: "Merged in PR #990 after the full local gate, independent Astra review, guided review verification, and green GitHub CI and macOS checks."
resolution: null
duplicate_of: null
---
The owner confirmed that the alpha desktop app should use the latest published metab runtime, document the exact compatibility floor, and avoid shims or duplicate qualification of older runtimes. Update the first-release requirement to published CLI 0.15.0, plus the declared plist, relevant refusal/version tests, release notes and app guides. For independent future releases, qualify the app with the latest published runtime while retaining coordinated source updates to app-consumed CLI contracts.

## Notes

The first desktop alpha floor is the latest published CLI, 0.15.0. Swift and Info.plist agree, older versions prompt for upgrade, and future patch floors are permitted. Current 0.15.0 was the sole runtime used in full native verification (853 Swift tests, release-tool script checks, 40 Node WebKit-driver tests). Guides link the live requirement and release notes record the compatibility version. Independent Astra senior and correctness staged reviews passed. Full repository check is underway.
