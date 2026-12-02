---
type: is
id: is-01m7hhr43k5rc7ytbxg1vx031s
title: Prepare the first signed Metabrowser macOS 0.1.0 release
kind: task
status: in_progress
priority: 1
version: 18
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
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
child_order_hints:
  - is-01m8jgrweze68w5w297vw5q06j
hold: null
hold_until: null
created_at: 2026-11-16T06:47:09.682Z
updated_at: 2026-12-02T03:11:23.757Z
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
