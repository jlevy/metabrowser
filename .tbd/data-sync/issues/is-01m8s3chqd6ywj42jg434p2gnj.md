---
type: is
id: is-01m8s3chqd6ywj42jg434p2gnj
title: Prepare and publish Metabrowser CLI 0.16.0
kind: task
status: closed
priority: 1
version: 33
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46618209107
    at: 2026-12-01T15:25:53.683Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46713919122
    at: 2026-12-01T18:58:32.699Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46768363833
    at: 2026-12-02T00:44:35.537Z
  - kind: issue
    url: https://github.com/jlevy/metabrowser/issues/1008
    title: CLI cloud handoff and source snapshots
    at: 2026-12-02T02:12:02.326Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1010
    title: Production shutdown candidate for CLI 0.16.0
    at: 2026-12-02T03:21:05.751Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46802852465
    title: Main hosted verification after shutdown fix
    at: 2026-12-02T03:30:28.583Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1020
    at: 2026-12-02T22:37:30.579Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1019
    at: 2026-12-03T02:05:29.464Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1027
    at: 2026-12-03T02:05:29.465Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47016665059
    at: 2026-12-03T02:05:29.465Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1033
    at: 2026-12-03T02:41:35.920Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47021595083
    at: 2026-12-03T02:58:06.718Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47030282828
    at: 2026-12-03T03:53:37.515Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/releases/tag/v0.16.0
    at: 2026-12-03T04:12:25.365Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47033347281
    at: 2026-12-03T04:12:25.366Z
  - kind: other
    url: https://pypi.org/project/metabrowser/0.16.0/
    at: 2026-12-03T05:00:01.115Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47039008960
    at: 2026-12-03T05:00:01.116Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m7hhr43k5rc7ytbxg1vx031s
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
child_order_hints:
  - is-01m8wpk9pvp8v6ckrqp4f5feqd
  - is-01m8x1nm1dnmn0s5hr86de704s
hold: null
hold_until: null
review: null
created_at: 2026-12-01T15:25:47.627Z
updated_at: 2026-12-03T05:00:02.560Z
started_at: 2026-12-01T15:25:48.361Z
closed_at: 2026-12-03T05:00:02.559Z
close_reason: Published approved v0.16.0 on GitHub and PyPI, passed trusted publishing and independent released artifact/CLI/Skill checks, and verified the global uv install with YAML acceleration.
resolution: null
duplicate_of: null
---
After the focused stability changes land, run make verify and the installed-wheel comparison with CLI 0.15.0. Commit the experiment and generated report and assemble the changelog in a guided release-preparation PR. Record the exact green main commit and complete notes for approval. Publish through the existing PyPI workflow, smoke-test the published package, and use it as the minimum runtime for the first signed macOS app.

## Notes

2026-12-01 readiness audit. CLI 0.15.0 is published and verified on GitHub and PyPI. Main-head run 46768363833 at a19555fae failed a Chromium dark-theme assertion tracked by mb-80ws. The failed hosted jobs were queued for one retry. The stack sidebar and inline typography candidates passed focused verification, including reruns of the tests from the initial full-gate failures. The stack full gate runs first at two workers, with typography queued behind it. KPress 0.3.12 is published, is pinned on main, and includes upstream PR #88. After the selected stability changes qualify, run the installed-wheel comparison with 0.15.0, assemble the guided release-preparation PR, and record the exact green source and notes for approval. The first signed macOS release depends on publication of this CLI and pins the latest one published on PyPI.

Hosted CI on a19555fae is green after the one tracked retry (run 46768363833 attempt 2). The follow-up paint fixture passed locally. Native Setup and Doctor PR #1000 remains open on review C1/C2 (mb-vwh1 and mb-pcrx); the Settings resize follow-up is still local. The signed app signing doctor reports the missing release keychain, Developer ID G2 intermediate, and notary profile. GitHub immutable releases and protected release tags remain owner setup.

CLI-first handoff. Release publication is on hold. The shutdown candidate is 86b29b59aa7c5e59332e6fc19b2f11383291527a with independent technical clearance and a passing installed-wheel server startup and stdin-close test. Full verification and performance follow-up remain required. Existing CLI stack and typography gates continue. Parked the waiting native-only Settings queue so it cannot delay CLI shutdown verification. 0.16.0 still needs the exact post-merge comparison, reviewed release-preparation PR, and full SHA plus notes for approval.

CLI ownership resumed from the cloud. The cloud recovered the macOS shutdown patch byte for byte and measured it on hosted macOS. Opened production-only #1010, verified its guide, and posted exact senior and performance reviews. Current main f2ceeda8853ff6d2beeb645fbfd6a216a227d70a is green. Provisional changelog contains 26 bullets from 17 merged and five pending fragments. Stack f3960e732 and typography are still local or in the verified GitHub handoff patches. The external scratch volume is disconnected, and full candidate make verify and previous-release comparison still need a provisioned build environment. Prepare through the final reviewed SHA and notes for approval.

PR #1010 merged at c4bf11cd5cd93290c16fa72ad94fd27da7dda526 after exact-head hosted CI and both reviews. Closed mb-dhfy. Main follow-up CI is 46802852465. The remaining focused code is stack f3960e732 and typography from #1008. Built the initial changelog preview from 22 fragments, 26 entries. PyPI trusted publishing workflow and the unused tag were checked. The exact candidate and full comparison are pending.

Post-merge main CI 46802852465 completed green across 47 passing jobs at c4bf11cd5cd93290c16fa72ad94fd27da7dda526. Stack and typography are linked as remaining release prerequisites. The previous published control wheel was streamed from PyPI and its SHA-256 matched exactly. macOS still did not detect spud-ext2 at the end of this readiness pass.

2026-12-02 release scope. User requested CLI 0.16.0 end to end as the basis for the first native release. Keep only focused, reviewed improvements. Monospace #1020 landed at 4ebd788a3. System preload #1019 has full exact-head CI green. Scope also includes the operational correctness stack #1024/#1025, advisory guide outline #1027, and verified stack tally and Git ancestry fix #1028. Native Doctor #1000 remains a separately qualified native candidate. Final main verification, fresh installed-wheel performance comparison and committed evidence, a guided release-prep PR, exact source/notes approval, and post-publication registry verification remain.

All selected runtime changes are merged. System font #1019 landed at fd1beafda5920f07019eb1f51512888a357b8e9d; advisory guide outlines #1027 landed at 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7 after the exact latest main checks. Runtime source for the release gates is 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7. Stock hosted make verify and the five-pair installed-wheel project-10 comparison are being dispatched independently. The separate vidtk warning #1032, its historical path-attribution mb-27ol, CI deadline follow-ups, and native Settings remain outside the product cutoff. Do not publish until comparison, release prep PR and exact commit/notes approval.

Draft release-preparation PR #1033 at 266b9e886e192da62cdec623487cd53b20e13445 passed hosted CI 47021595083 and independent docs-only review. Local lint and 416 focused checks passed. The guide resolved all three flat steps and six references. It assembles 35 already-landed fragments and records exp-143 as unresolved. Exp-144 traced diagnosis is locally committed at 32df49da8bfa51fdb10e3a21a2195004fc0ed77d on the same preparation branch and will be pushed together with the independent exp-145 record to avoid another separate draft CI cycle. Exp-145 run 47023777184 from isolated driver 6a6a866c5844155cf84f40a9e8c3a88ee57387a3 keeps the original control/candidate bytes and decision rules. No tag, release, or product source change.

Release-preparation PR #1033 merged at 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6 after exact 87fbd613 CI 47027481896 and prior main CI 47016665059 passed. The merged diff only assembles 35 fragments and records the three performance experiments. The fragment queue contains only README.md and the CLI runtime, app, locks, and workflows are unchanged from the fully verified 541f4ddb. The release commit CI is 47030282828. Complete proposed notes are in #1033, byte-verified at SHA-256 6cb4f589ed2d0ae113d308b9e4531a394a8032ce6b4a608e53b1478dfe7c02ed. Tag v0.16.0 is unused. Ask for exact SHA and notes approval plus acceptance of remaining exp-143 uncertainty after merged CI passes. Do not publish before approval.

RELEASE_COMMIT=86902f246ac4d6b2ca93155d17d38fd1f3d42bb6. Main CI 47030282828 attempt 2 completed green after retrying only the tracked seven-minute Python 3.12 unit shard cancellation (attempt 1 job 143993281859 reached 99%; retry 143998618142 passed). Only changelog.d/README.md remains in the CLI fragment queue. v0.16.0 tag is absent. Complete GitHub notes from #1033 match .bench/cli-0160-release/release-notes-0.16.0.md at SHA-256 6cb4f589ed2d0ae113d308b9e4531a394a8032ce6b4a608e53b1478dfe7c02ed. Waiting for maintainer approval of exact commit and notes, including explicit disposition of exp-143; exp-144 diagnosis and passing exp-145 retained. Once approved publish from exact SHA, watch PyPI, run isolated released CLI and public Skill probes, and update the global CLI before qualifying the native floor.

Maintainer approved publishing CLI 0.16.0 after seeing exact source, full release notes and remaining exp-143 uncertainty. GitHub release and tag v0.16.0 published at 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6; GitHub tag resolution confirmed. PyPI workflow 47033347281 in progress. Keep release tracking open through registry and fresh-install verification.

GitHub v0.16.0 published on approved 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6. Approved notes match the published body byte-for-byte. Official trusted PyPI publish and its full exact-tag verification succeeded in 47033347281. PyPI wheel SHA-256 4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795; sdist SHA-256 55b63dab1e7448d7d2a315f7b22a690e53296aa1f5d3cd11a911a4dee0495039. Independent hosted run 47039008960 succeeded on both artifacts, three fresh CLI invocations, Doctor, and an exact-SHA fresh project-local Metabrowser Skill installation. Global uv install upgraded both real launchers to 0.16.0 on CPython 3.14.7, preserving ruamel.yaml.clib 0.2.15. The initial local launch stall cleared; repeated version, Doctor, and local Git identity checks passed. The signed native release remains independent. Retain exp-143 interaction-p95 evidence and mb-3dwk for any later attribution work.
