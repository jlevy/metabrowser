---
type: is
id: is-01m7hhr43k5rc7ytbxg1vx031s
title: Prepare the first signed Metabrowser macOS 0.1.0 release
kind: task
status: in_progress
priority: 1
version: 35
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/958
    at: 2026-11-29T04:04:11.241Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-01T15:27:11.175Z
  - kind: other
    url: https://pypi.org/project/metabrowser/0.15.0/
    at: 2026-12-01T15:27:11.176Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46795867881
    title: Green native baseline on f2ceeda88
    at: 2026-12-02T03:11:22.762Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T02:09:08.298Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46999845181
    at: 2026-12-03T02:09:08.991Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46999845225
    at: 2026-12-03T02:09:08.992Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47008925217
    at: 2026-12-03T02:09:08.992Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47008925055
    at: 2026-12-03T02:09:08.992Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1058
    at: 2026-12-03T22:19:12.889Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47217345105
    at: 2026-12-03T22:27:31.635Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47222282663
    at: 2026-12-03T23:05:05.556Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47469200684
    at: 2026-12-05T02:53:03.587Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47469744895
    at: 2026-12-05T02:53:03.588Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47485783235/artifacts/15917608965
    title: Exact candidate ad hoc package and native graceful quit proof
    at: 2026-12-05T06:06:34.954Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
child_order_hints:
  - is-01m8jgrweze68w5w297vw5q06j
hold: null
hold_until: null
created_at: 2026-11-16T06:47:09.682Z
updated_at: 2026-12-05T23:04:18.170Z
started_at: 2026-11-29T04:04:10.809Z
---

## Notes

2026-11-17 owner decisions in chat: (1) build the publishing plan's Phase 1 tooling beads (mb-qu6j, mb-4hwg, mb-tfap, mb-xd4o, mb-u36j, mb-63cx) now, before macos-v0.1.0, as the plan's rollout requires; (2) Q8: the agent creates the macos-v0.1.0 tag after the owner approves the image's SHA-256 and notes. Q6 (arm64 only) and Q7 (notarize twice) take the plan's recommendations. PR B (floor 0.13.0, isReleased) merges after the PyPI publish is verified.

2026-11-17 coordinator: Q8 timing. The owner chose who (the agent), not when, so the plan's order stands: after the owner approves RELEASE_COMMIT and the notes, the agent creates macos-v0.1.0 on that commit before the build, because gh release create --verify-tag needs the tag; the owner approves the image's SHA-256 before the draft is published. Tooling is in the stacked PRs #509 (mb-qu6j, mb-tfap) and #510 (mb-4hwg, mb-xd4o, mb-u36j, mb-63cx).

2026-11-20 audit: absorbs mb-0wqe (set MetabRequirement.isReleased when the release publishing the app's floor is out; closed as a duplicate). The floor has since moved from 0.12.1 to 0.13.0 (skills/metabrowser/SKILL.md), so this bead's PR B owns isReleased (apps/macos/Sources/ShellCore/Setup/MetabVersion.swift) and its docs.

2026-11-22 state: still blocked on the 0.13.0 PyPI release (mb-b246, which waits on mb-d515, which waits on the owner merging and releasing jlevy/kpress#80 per mb-tbq9) and on the owner's signing setup (mb-21t6, mb-0msg). MetabRequirement.isReleased is false and minimumRelease is 0.13.0 on main 3b2cfe142. Release-path bug mb-im90 (ARCHES normalization) is being fixed now. The test matrix before publishing is mb-5fp7 and the WebKit rerun is mb-76nv (both under mb-1apq).

2026-11-22 walkthrough: the CLI release is first and has a separate changelog PR #727. The arm64 development DMG rehearsal verified the mounted app, architecture, source/version stamp, and checksum. The first public Mac image still needs the PyPI runtime, exact source approval, the owner signing setup, the WebKit rerun, and download/launch checks. Kerm's check_mac_dmg.sh uses the same mount, codesign, and Gatekeeper checks now exercised by Metabrowser's release scripts, which also enforce team, notarization tickets and checksum.

Owner requested clear release titles on 2026-11-22 PT. Use metabrowser-desktop for the native release title, with the existing macos-v0.1.0 tag. The separate CLI release is titled metab-cli v0.13.0, with existing v0.13.0 tag and metabrowser PyPI package. This approval was for the CLI release first.

PR #958 sets the first native app’s floor to the published metab 0.14.0 and enables released setup. On 5038f146f906f270720bf8c3e852fe06a29f50d1, the exact PyPI runtime passed make macos-test including LiveMetabTests (850 Swift tests), release-logic script checks and 40 WebKit driver tests. The native signed distribution still follows the separate build, signing, notarization, owner approval and download checks in the app release runbook; this PR begins none of those operations.

The current desktop baseline is CLI 0.14.0. The earlier version-floor and isReleased portion of this bead was completed by mb-gxxe and merged in #958. Exact post-merge macOS and general CI and full repository verification passed. A local arm64 developer bundle with that floor built and verified with an ad hoc signature. The remaining work here is the live WebKit release gate and the first signed, notarized desktop distribution, including its artifact verification.

### November 28 desktop preflight

The current proposed 0.1.0 desktop source is main at 2cde5c676d3bde493049d46458a67c73cdd86abd. The version is already 0.1.0, the published 0.14.0 CLI is installed, the exact main CI and macOS workflow passed, and the native baseline full gate passed on its identical tree. The desktop tag is absent. The first release should stay on this qualified baseline while the navigation, plugin and inventory changes are reviewed independently. Cached Universe tables follow a separate dependency chain starting with SoftSchema #81.

The read-only signing doctor found Xcode 26.6 and notarytool available. The dedicated release keychain, installed Developer ID G2 intermediate and metabrowser-notary profile are missing. GitHub reports immutable releases disabled and no repository rulesets. The Mac is on AC, with Low Power Mode enabled and a one-minute load average over 120 at preflight. This is unsuitable for interpreting the live WebKit release benchmark.

2026-12-01 preflight: CLI 0.15.0 is published and validated. The fixed and reviewed Setup and resize layers are preparing for the formal stack. The planned 0.16.0 CLI cut is tracked in mb-a32r. The macOS package will pin the new published CLI after its PyPI checks. An arm64 ad hoc DMG rehearsal and installed-runtime native checks succeeded. The dedicated release keychain, Developer ID G2 intermediate, and notary profile remain missing from the offline signing check.

2026-12-01 native prep. The cloud agent owns CLI 0.16.0. Current main f2ceeda8853ff6d2beeb645fbfd6a216a227d70a passed native workflow 46795867881 and general CI 46795867822. Hosted development DMG and unsigned release rehearsal passed at that baseline. Draft #1000 has one docs index conflict. The reviewed Doctor follow-up and resize transfer are on GitHub, and the matching Check Setup resolution passed Swift syntax parsing. Integrated tests and the unsigned DMG for the final native source await spud-ext2, which the Mac currently does not detect. Release notes are drafted for the planned published CLI 0.16.0 and the two Settings changes. Update the native floor, notes, and installation guide after PyPI verification. Owner signing setup, immutable releases, and tag protections remain pending. No macOS release tag exists.

Native readiness snapshot, December 2, 2026 (read-only; no release approval).

The inspected main was 4ebd788a3df646748d4771f8acd8ae54ae2cf224. Doctor #1000 is exact green b254b186fbefe50199b834ea6caeca0c4ae6f271; its merge with that main is clean (tree b13d9c514d082248e52202bac73f67b33da06659), with identical native subtree 7c8810166a095a43eb05a201b1ad7072aa6ca74d. Resize/path work is the focused formal child #1029 in stack #1030, currently awaiting exact hosted verification. Optional navigation history #930/#940/#941 and demo tooling are not first-release requirements.

Offline make macos-signing-check reported three problems and no warnings: dedicated release keychain absent, reviewed Developer ID G2 intermediate not installed, and metabrowser-notary profile absent. Xcode 26.6, Swift 6.3.3, macOS 26.5.2, and notarytool 1.1.2 are available. Identity validity cannot be established without the release keychain. GitHub immutable releases are disabled, rulesets are empty, and no macos-v tag or release exists. Owner O1–O3 and O5 in apps/macos/README.md#owner-setup remain real prerequisites (mb-21t6). CI signing O4 and the cask O6 follow the first local release. Host was on AC with Low Power Mode enabled, with limited internal free space; do not interpret a new WebKit measurement under those conditions (mb-0msg, mb-76nv). The clean-account/signed-download matrix remains mb-5fp7.

Baseline artifact evidence: successful macOS run https://github.com/jlevy/metabrowser/actions/runs/46999845225 uploaded raw development artifact 15670445513, Metabrowser-Dev-0.1.0-arm64.dmg, 1,858,472 bytes, SHA-256 0e3092dc80e93394518550ceb9db25f84e4d0326cbff6db7a970fe4c52478385. Its digest matches the GitHub record. EXPECTED_ARCHES=arm64 scripts/check-dmg.sh passed layout, architecture, signature, hardened-runtime and canary-icon checks. Read-only mount inspection found source f7b7b1a512ce69376859c4f166da6a822f278a37, the Actions merge of b254 into ff8e2b24b1878c4efa9420bd0d36a9abff6328a2; dev variant, app 0.1.0, minimum macOS 26.0 and CLI 0.15.0. It was never launched or registered. This ad hoc development artifact is not a signed-release candidate. With current gh 2.98.0, gh run download tried to unzip this archive:false artifact; the raw artifact API download worked and was checked against its recorded digest.

Post-publication qualification plan (not executed; wait for verified CLI 0.16.0 and root approval of exact inputs):

1. Record the published wheel filename/PyPI digest, selected requirement/interpreter, and the reviewed native RELEASE_COMMIT. Update the Swift minimum, Resources/Info.plist, notes and installation guide together after publication; keep isReleased true only for the verified published version. Current source remains on 0.15.0.
2. Reuse the existing development environment, cache and interpreter. Install only the published runtime into a separate minimal task-owned uv tool prefix under a trusted private checkout's gitignored build/native-release-qualification directory; use explicit UV_TOOL_DIR/UV_TOOL_BIN_DIR, never the global tool. A prefix below /private/tmp fails native automatic-discovery trust by design, so do not weaken that check or use a wrapper to bypass it.
3. Use the installation guide's reviewed requirement (currently metabrowser[yaml-accelerator]==0.16.0 with --python 3.14+gil, after confirming the published extra), --refresh-package metabrowser, and the release-specific --exclude-newer-package exception for Metabrowser alone. Preserve the dependency cool-off in the approved uv.toml.
4. From an empty fixture cwd, run the installed absolute entry points with --version, --help, --doctor --json and --plugins --json; record outputs and actual installation identity. Then run the existing check_app_contract accepts against that absolute metab path and METABROWSER_SHELL_TEST_METAB=<published absolute metab> make macos-test. LiveMetabTests covers real discovery, process start/stop, Open Recent, links, cache and Doctor decoding; source contract goldens are complementary, not published-runtime proof.
5. Run the exact native/primary CI and the complete handoff gate for the final preparation commit, plus the documented WebKit and native hand checks under suitable conditions. Existing macos-app.yml uses the checkout CLI, so its current green live suite alone does not qualify the eventual PyPI 0.16.0 installation. Rehearse make macos-release NOTARIZE=0 at the final approved inputs; record source, runtime and artifact identities separately.
6. Follow the existing app runbook for source/notes approval, tag creation, owner unlock, signed app and image notarization, final checksum, draft attachment, BUILT=local EXPECTED_TEAM_ID download checks, owner LAUNCH=1/clean-account offline launch, and final checksum/notes approval before publication with --latest=false. Never rebuild or replace the approved signed bytes during promotion.

No live app, global CLI, runtime floor, tag, repository setting, or signing credential was changed in this readiness pass. The separately observed accepted-Quit/new-child condition at development source 55aa4959c59961491950d020a3516ae0cbb6397b is still read-only triage: logs must distinguish an AppKit modal deferral before applicationShouldTerminate from runtime/session admission after quitting begins. It is not attributed to Doctor.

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

Current readiness supersedes the earlier CLI version note above. CLI 0.16.0 is published. Draft native PR #1058 pins the intended CLI 0.17.0 floor with isReleased=false. At exact head 92526da4c8be5b0b9dd0a3341106f9c4f27d026e, primary CI 47222282732 and native CI 47222282663 both passed, including checkout-runtime live tests, app and DMG builds, ad hoc release rehearsal, and both downloader checks. The native hosted WebKit pilot stopped before collecting measurements because its visible display could not fit the fixed window. Final qualification against the published 0.17.0 wheel remains dependent on the CLI performance hold. Signing host and owner prerequisites can be checked independently.

User review scope excludes final signing, notarization, tag and publication. Exact isolated prospective main/#1058 merge a9685d185fa591f4a9011fcf1ff633c82c01df51 runs release-variant review rehearsal 47469200684 (NOTARIZE=0, ad hoc only, unchanged official native checks, checkout CLI). Separate hosted WebKit rehearsal 47469744895 uses the exact same source, temporary hosted display mode at 1600×1200, unchanged 1200×820 measurement and five-pair policy. Display capability artifact 15910303624 verifies that this mode exists. Native workflow outcome, published wheel qualification, and signing remain pending.

Exact prospective macOS review checkout a9685d185fa591f4a9011fcf1ff633c82c01df51 passed hosted shell, CLI contract, and ad hoc release-package rehearsal at https://github.com/jlevy/metabrowser/actions/runs/47469200684. Checked all 25 artifact-member hashes, strict deep ad hoc signature, bundle version 0.1.0 and required metab 0.17.0. Arm64 review DMG SHA-256 daa818d2e55f83f71ece780b36c9e1967916477e7ee11383a86b9ded4daa979e; artifact https://github.com/jlevy/metabrowser/actions/runs/47469200684/artifacts/15911705105. Signing, published CLI qualification, tag, and app publication are owner review steps. WebKit hosted attempt https://github.com/jlevy/metabrowser/actions/runs/47469744895 achieved a 1600×1200 display but ended at quiet-load admission, with zero samples. Artifact 15911331844 verified. Keep WebKit gate pending.

Load-admission-only recovery runs at https://github.com/jlevy/metabrowser/actions/runs/47470979859. The previously measured preflight recorded 50 seconds below the unchanged CPU-adjusted threshold at timeout, with zero browser observations. Astra reviewed manifest d5575924cb8fc098c48a73704b6f7a23d133f74526a9caa154fd69ec04e59086 and the retained zero-sample evidence. The hosted recovery extends the waiting window to 16 minutes, keeping the quiet criterion, display, source, five pairs, and gate unchanged.

Release activation installation-doc patch SHA-256 53a4563c4b7ce5670685e6aabba527243350f1c4ea0a2a998f9f99a867208b31 at .bench/cli-0170-final-user-review/native/public-installation-docs/public-installation.patch. Astra approved the final patch. Forty-one install, user-guide value, docs links, and help-topic tests passed against the exact prospective source plus patch. It describes the DMG, checksum and update workflow and preserves the development build. Include it in the native activation commit after CLI publication and before the app is cut. The pending draft and published docs still describe the current preview.

Actual packaged app lifecycle passed on fresh hosted macOS in https://github.com/jlevy/metabrowser/actions/runs/47474629403. Exact ad hoc package and development CLI, visible AppKit window, verified owned loopback server and live fixture HTML/raw/tree, normal app quit, server PID gone and process group absent (signal 0 returns ESRCH), origin refuses new connections, no fallback cleanup. Authenticated artifact https://github.com/jlevy/metabrowser/actions/runs/47474629403/artifacts/15913550638, ZIP SHA256 dd15fa8777eea01b83c6b26d76772ea572d3e0470df93e7276f923ad62175b5c. First observer refusal remains retained at https://github.com/jlevy/metabrowser/actions/runs/47473029318/artifacts/15912592468. Its event log proved the app served; the controller's Foundation path omitted the trailing slash used by the product to hash the log name. Corrected observer used unchanged acceptance and fallback constraints. Native render qualification still pending under mb-76nv.

2026-12-04 exact package rehearsal: source c1cd199b06a7dad2db45e8362603910afee98839 with isolated development metab 0.17.0.dev340+64f7afb (wheel SHA-256 86f3b67efe4df83060a08729ae7146dc0fb1b36ffeb0c595198ee0709cef2504). Run 47485783235 verified the arm64 review DMG (SHA-256 7e8f4048107831e560e875f5cd91096c2760ba811bed62b93baf796563696967), actual visible AppKit window, fixture serving and normal Quit. The process group returned ESRCH, the listener refused connections, and no fallback cleanup ran. This qualifies the package and lifecycle rehearsal only. Published-runtime validation and full native performance qualification remain open. The installed app and global CLI were untouched.

Current offline signing doctor and GitHub settings readback preserved at manifest ac9f0eaf. The held CLI wheel, exact ad hoc review DMG, and review checklist still match their pinned digests. The dedicated release keychain, installed Developer ID G2 intermediate, and notary profile remain missing. The repository dedicated endpoint confirms immutable releases disabled and a ruleset read found no tag ruleset. CLI startup and native performance holds remain, and native still needs a published CLI compatibility rehearsal. No credentials, settings changes, signing, notarization, tags or publication.

Direct Git tree readback 4d43ea98 proves the exact #1058 draft 92526da4 and ad hoc rehearsal c1cd199b have matching native app source, resources, packaged inputs and scripts. Only the webkit-gate subtree differs among 14 app-root entries. Exact draft ci-ok job 144671206604 green (15 green, two skipped). This does not qualify the final published CLI runtime, gate, or signatures.
