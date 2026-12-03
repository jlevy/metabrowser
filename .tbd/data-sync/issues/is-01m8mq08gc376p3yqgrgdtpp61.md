---
type: is
id: is-01m8mq08gc376p3yqgrgdtpp61
title: Prepare the first Metabrowser macOS release after the CLI candidate is ready
kind: task
status: in_progress
priority: 1
version: 27
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/990
    at: 2026-11-30T21:12:45.734Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-03T02:09:08.643Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T02:09:08.644Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46999845181
    at: 2026-12-03T02:09:09.338Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46999845225
    at: 2026-12-03T02:09:09.339Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47008925217
    at: 2026-12-03T02:09:09.339Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47008925055
    at: 2026-12-03T02:09:09.339Z
  - kind: other
    url: https://pypi.org/project/metabrowser/0.16.0/
    at: 2026-12-03T05:18:05.959Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47039008960
    at: 2026-12-03T05:18:05.960Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1036
    at: 2026-12-03T05:41:53.009Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47042643306
    at: 2026-12-03T05:44:04.636Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47043315514
    at: 2026-12-03T05:44:04.637Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4
    at: 2026-12-03T06:13:26.432Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47044105423
    at: 2026-12-03T06:33:02.778Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47048312401
    at: 2026-12-03T06:33:02.778Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47048312508
    at: 2026-12-03T06:33:02.779Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47055368263/attempts/2
    at: 2026-12-03T07:27:57.047Z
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
  - is-01m8x5dbhkh5h5js6v3089arcx
  - is-01m8x5p5vkm78zmeq6zrn5b627
hold: null
hold_until: null
created_at: 2026-11-29T22:32:24.329Z
updated_at: 2026-12-03T07:27:57.048Z
started_at: 2026-11-30T18:06:45.877Z
---
Run the first-release checklist after the CLI candidate is fully verified. Confirm the published minimum runtime, exact native candidate and clean installation rehearsal. Check the signing doctor, notarization, repository prerequisites and owner approval gates. Record evidence and any remaining owner-only release steps.

## Notes

CLI 0.15.0 is published and verified. The installed development app restarted on the released CLI with four local servers verified. The app source still has published minimum CLI 0.14.0. The first native release notes and independent product history are being prepared in mb-2qva. Read-only preflight on November 30 found Xcode and notarytool available, with the release keychain, Developer ID G2 intermediate, and notary credential profile still missing. GitHub reports immutable releases disabled, no tag rulesets, and no app release tags. A signed desktop artifact still needs those prerequisites plus the published-image and exact release approval gates.

The native Setup candidate 409cb09c3 passed 860 Swift tests, release script checks, 40 Node tests, and an ad hoc arm64 DMG rehearsal using published metab 0.15.0. The read-only signing doctor still reports the missing release keychain, Apple Developer ID G2 intermediate, and notarization profile. The official tag and publication remain pending.

PR #990 subsequently merged the CLI 0.15.0 floor and distinct native release notes. The Settings resize stack at 6abf839f7 passed 862 Swift and 40 WebKit driver tests against the published CLI, plus 13 focused native window checks within that suite. The integrated developer build d7d8eb092, build 6693, is running with the pre-existing Contents update and selected runtime preserved. Astra found no integration issues against the published CLI. The first signed public app artifact remains gated on the release keychain and identity, Developer ID G2 intermediate, notary profile, and the published-image checks.

2026-12-01 readiness audit. Main records released CLI 0.15.0 after PR #990. Prepare the signed app on the next published CLI from mb-a32r. Setup #1000 and its resizable Settings follow-up are in the stabilization queue. The first release uses local signing and notarization. Finish the signing prerequisites, repository release controls, exact source approval, and the signed draft download and launch checks. CI signing and the Homebrew cask follow the first release.

Native readiness refreshed on December 2: see mb-1d8p for the canonical offline signing report, exact CI development artifact digest/source and reproducible post-publication CLI 0.16.0 qualification plan. Actual owner prerequisites remain O1–O3/O5 (mb-21t6), suitable host conditions/WebKit (mb-0msg/mb-76nv), and clean-account draft download checks (mb-5fp7). Doctor #1000 is exact green; resize/path child #1029 is formally stacked in #1030 and awaiting its new exact checks. No floor, tag, credential, live app or global CLI changes.

### Native readiness update, December 3, 2026 UTC

This dated update supersedes earlier statements that #1000 has unresolved conflicts or
that #1029 awaits hosted verification; earlier evidence remains historical.

- Setup and Doctor PR #1000 is independently reviewed at exact head
  b254b186fbefe50199b834ea6caeca0c4ae6f271. Primary CI succeeded:
  https://github.com/jlevy/metabrowser/actions/runs/46999845181 . Native CI succeeded:
  https://github.com/jlevy/metabrowser/actions/runs/46999845225 .
- Focused Settings resize/path PR #1029 is independently reviewed at exact head
  64ce97941e7b44c0e43825db6b160d136ac45c7e, above the unchanged #1000 parent in formal
  stack #1030. Exact primary and combined-stack CI succeeded:
  https://github.com/jlevy/metabrowser/actions/runs/47008925217 . Native CI succeeded:
  https://github.com/jlevy/metabrowser/actions/runs/47008925055 . The native run passed
  881 Swift tests, app and DMG builds, an ad hoc release rehearsal, and both downloader
  image checks. A single targeted retry of the documented mb-y7lw tooltip-row flake
  passed without source or assertion changes.

The provisional public notes are
`.bench/cli-0160-release/native-first-release-notes-preview.md`, an ignored preparation
file, not committed release notes.
They describe the app version 0.1.0 separately from the CLI history and make CLI 0.16.0
contingent on publication and qualification.
The current CLI candidate source is 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7. At this
update v0.16.0 is not published, and the committed native minimum remains 0.15.0. These
green native workflows use the checkout runtime; they do not qualify an eventual
published 0.16.0 installation.
After publication, record the wheel/runtime identity and qualify the exact approved
native source against that installed CLI before changing the native minimum and final
notes together.

Remaining release gates stay separate from this green source scope: owner O1–O3/O5 in
`apps/macos/README.md` (dedicated release keychain and valid nonexportable Developer ID
identity, reviewed G2 intermediate, notary profile, immutable releases and tag
protection; mb-21t6), suitable host conditions and the WebKit gate (mb-0msg/mb-76nv),
and the signed draft/clean-account download matrix (mb-5fp7). The owner approves the
exact release source and notes, unlocks the release keychain for the authorized signing
session, and validates the signed/notarized/stapled app and image.
Preserve the approved signed bytes and digest; run the draft download checks with the
expected Team ID, owner LAUNCH=1, and a browser download plus offline first launch on a
clean account or VM. Record the final checksum/notes approval before publication.
CI signing and the cask remain later work.

This reconciliation updates bead notes and refs only.
Public source, the user app, PRs, signing credentials, and release state are unchanged
by this work.

CLI 0.16.0 is published and its independent package/Skill gate passed. Verified published --doctor --json and --plugins --json against the active native contract, including all 18 built-in roots. Reinstalled global accelerated runtime and checksum-verified hosted native development archive from run 47008925055 (app artifact 15672939972, source d41ef657a6863b2ef79d812733c4301e0dab1e3a; native tree equals #1029 64ce9794). Replaced the preview with rollback preserved, gracefully stopped old servers, reopened Trading through metab, verified fresh app 54544 / child 54626 and the loopback Git identity. Native release floor is still to be raised above the refreshed Setup and Settings stack, then exact published-runtime hosted qualification. Signing doctor still reports missing release keychain, G2 intermediate installation, and notary profile. GitHub immutable releases is false. No signed build or release tag created.

### CLI 0.16.0 native preview and qualification

The global CLI is now metab 0.16.0. The installed local developer build is 0.1.0, build 6906, source 5ea6d29c6290a0562d4e094de58fdbaa7b3903fa from hosted native run 47042643306. It requires CLI 0.16.0. Its archive digest and native bundle signature passed. The prior preview bundle was retained for rollback. The app and its owned servers restarted, Trading opened through metab, and its fresh server completed indexing.

The published PyPI runtime run 47043315514 passed all 881 Swift tests, 40 Node tests, and the release script checks. It loaded the accelerated YAML parser and decoded Doctor and all 18 built-in plugin records in the production native readers. The native and runtime source trees are identical after the installation-only correction at 43bb3817. This qualifies the developer candidate. Signed publication still needs the separate owner controls, signing credentials, and clean-account download and launch checks.

### Stabilization merged

Stack #1030 landed atomically at d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4 after exact green PR checks and a successful permitted retry of the earlier main navigation flake. The resulting Git tree exactly matches the preflight. The local developer bundle contains identical native source. The separate full make verify run 47044105423 on reviewed head 43bb3817 exited 0, including 11,416 parallel tests, 84 serial tests, 102 Chrome tests, 169 golden files, dependency audits and installed-wheel checks. The post-merge native packaging and downloader run 47048312401 passed. The release prep bead remains open for signing and the clean-account release checks.

### Native release readiness recheck

The installed 0.1.0 developer bundle verifies and uses the published CLI 0.16.0. The live Trading server answered identity and completed indexing. Native packaging and the full verification of the reviewed native candidate passed. The Full Markdown and standalone-file navigation work in mb-oj6w and mb-kbkg is independent of this release. The current demo-only update changed a development submodule and its plan. It left native and CLI product source intact.

The read-only signing doctor still reports the release keychain, Developer ID G2 intermediate in the login keychain, and the notary profile missing. Xcode and notarytool pass. Repository immutable releases and release tag protections are still unconfigured. The clean-account release launch and local WebKit performance rerun remain open. At the recheck, external build scratch was unavailable and the internal disk had 9 GiB free. No release tag or signing credentials changed.
