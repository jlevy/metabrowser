---
type: is
id: is-01m8mq08gc376p3yqgrgdtpp61
title: Prepare the first Metabrowser macOS release after the CLI candidate is ready
kind: task
status: in_progress
priority: 1
version: 12
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/990
    at: 2026-11-30T21:12:45.734Z
delegate: codex@spud10
labels:
  - release
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
child_order_hints:
  - is-01m8prfpfpdnhs7efxfnfjjw4w
  - is-01m8pwgrmxc3bks0q02j72qq34
  - is-01m8qggczycmm87fjykkd43ef9
  - is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
created_at: 2026-11-29T22:32:24.329Z
updated_at: 2026-12-03T01:08:06.093Z
started_at: 2026-11-30T18:06:45.877Z
---
Run the first-release checklist after the CLI candidate is fully verified. Confirm the published minimum runtime, exact native candidate and clean installation rehearsal. Check the signing doctor, notarization, repository prerequisites and owner approval gates. Record evidence and any remaining owner-only release steps.

## Notes

CLI 0.15.0 is published and verified. The installed development app restarted on the released CLI with four local servers verified. The app source still has published minimum CLI 0.14.0. The first native release notes and independent product history are being prepared in mb-2qva. Read-only preflight on November 30 found Xcode and notarytool available, with the release keychain, Developer ID G2 intermediate, and notary credential profile still missing. GitHub reports immutable releases disabled, no tag rulesets, and no app release tags. A signed desktop artifact still needs those prerequisites plus the published-image and exact release approval gates.

The native Setup candidate 409cb09c3 passed 860 Swift tests, release script checks, 40 Node tests, and an ad hoc arm64 DMG rehearsal using published metab 0.15.0. The read-only signing doctor still reports the missing release keychain, Apple Developer ID G2 intermediate, and notarization profile. The official tag and publication remain pending.

PR #990 subsequently merged the CLI 0.15.0 floor and distinct native release notes. The Settings resize stack at 6abf839f7 passed 862 Swift and 40 WebKit driver tests against the published CLI, plus 13 focused native window checks within that suite. The integrated developer build d7d8eb092, build 6693, is running with the pre-existing Contents update and selected runtime preserved. Astra found no integration issues against the published CLI. The first signed public app artifact remains gated on the release keychain and identity, Developer ID G2 intermediate, notary profile, and the published-image checks.

2026-12-01 readiness audit. Main records released CLI 0.15.0 after PR #990. Prepare the signed app on the next published CLI from mb-a32r. Setup #1000 and its resizable Settings follow-up are in the stabilization queue. The first release uses local signing and notarization. Finish the signing prerequisites, repository release controls, exact source approval, and the signed draft download and launch checks. CI signing and the Homebrew cask follow the first release.

Native readiness refreshed on December 2: see mb-1d8p for the canonical offline signing report, exact CI development artifact digest/source and reproducible post-publication CLI 0.16.0 qualification plan. Actual owner prerequisites remain O1–O3/O5 (mb-21t6), suitable host conditions/WebKit (mb-0msg/mb-76nv), and clean-account draft download checks (mb-5fp7). Doctor #1000 is exact green; resize/path child #1029 is formally stacked in #1030 and awaiting its new exact checks. No floor, tag, credential, live app or global CLI changes.
