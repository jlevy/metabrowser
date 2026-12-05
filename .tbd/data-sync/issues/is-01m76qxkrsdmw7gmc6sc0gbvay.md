---
type: is
id: is-01m76qxkrsdmw7gmc6sc0gbvay
title: Rerun the WebKit gate under normal conditions
kind: task
status: in_progress
priority: 1
version: 23
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47217345105
    at: 2026-12-03T22:27:32.029Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478442025/artifacts/15915443681
    at: 2026-12-05T04:56:00.600Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47482877876/artifacts/15917109132
    at: 2026-12-05T05:47:31.247Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47484432961/artifacts/15917866068
    at: 2026-12-05T05:47:31.248Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47485901178
    at: 2026-12-05T06:06:35.338Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47486675451
    at: 2026-12-05T06:06:35.339Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47487003243
    at: 2026-12-05T06:06:35.339Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47487003243/artifacts/15919456893
    at: 2026-12-05T06:28:08.918Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47488914324
    at: 2026-12-05T06:28:08.932Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47486675451/artifacts/15919697427
    at: 2026-12-05T06:39:41.321Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47489879026
    at: 2026-12-05T06:39:41.322Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47488914324/artifacts/15919744205
    at: 2026-12-05T06:57:44.288Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47489879026/artifacts/15920517883
    at: 2026-12-05T06:57:44.289Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47490825715
    at: 2026-12-05T06:57:44.289Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47491463935
    at: 2026-12-05T06:57:44.289Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
child_order_hints:
  - is-01m924vgxh4tmf9zs8rv9veyv3
hold: null
hold_until: null
created_at: 2026-11-12T02:03:22.264Z
updated_at: 2026-12-05T07:32:19.386Z
started_at: 2026-12-03T22:34:59.613Z
---
The gate ran with Low Power Mode on (WebKit drew at 30 fps), the screen locked, and load average 9-15 from other agents. An unlocked trial matched the source-view ratio. mb-551q landed in jlevy/metabrowser#367; after it the source view's first Load more on the gate's 16 MiB file still measured 2.25-2.46x Chrome (mb-dl7d). A clean run (make macos-webkit-gate, about 15 min, needs Chrome) with the screen unlocked and Low Power Mode off should confirm every verdict; the owner then decides whether the remaining failures call for the brief's Electron fallback (mb-gvtw).

## Notes

2026-11-22: raised to P1, since mb-1d8p requires the WebKit gate rerun on the candidate before the signed build. It needs the quiet host from mb-0msg (Low Power Mode off, disk freed).

2026-12-03 hosted prerequisite rehearsal: no measurements were admitted. Isolated diagnostic branch codex/native-webkit-diagnostic-0170, workflow-only commit ff41182e319e87cd1434a5dcfb0a53345ec121e0, checked out exact native draft 168aadd49d8b3a50ab596557b9d4de0587bdde65 and installed its locked development runtime, metab 0.17.0.dev225+168aadd (+1 commits, 168aadd). Run https://github.com/jlevy/metabrowser/actions/runs/47217345105, job 144650223837, completed failure at 2026-12-03T22:32:37Z. No signing, publishing, secrets, native source changes, or gate threshold changes.

Host evidence: macos-26 standard runner, Apple M1 (Virtual), 3 cores, 7 GiB RAM, macOS 26.7.2 (25G332), Xcode 26.6 (17F113), Chrome 158.0.8127.89. Low Power Mode was false and power source AC. AppKit reported a single visible screen 1024 by 674 logical pixels at scale 1; it cannot contain the protocol's fixed 1200 by 820 content window. system_profiler reported an empty SPDisplaysDataType list; that is not evidence of no AppKit screen. Preflight assertion 'no visible display can contain the protocol window' stopped execution before the clamp pilot, corpus generation, and full five-pair measurements. Load at host snapshot was 63.664/44.300/19.177 on 3 virtual cores, so this was not proven quiet either. No rerun or larger paid runner was started.

Evidence artifact: https://github.com/jlevy/metabrowser/actions/runs/47217345105/artifacts/15780560571 ; 1388-byte ZIP; SHA256 ce1a0a3f68b3d2671e86543ccd92db6936e5afd648c37becaf01ec5dd2ac37e0 ; retains identity.json, gui.json, host-before.json for 30 days. The exact observations needed to reproduce this conclusion are recorded above so the failure remains understandable after artifact expiry. The isolated workflow preserves its admission checks and unmodified full invocation.

Alternative/readiness check: gh api repos/jlevy/metabrowser/actions/runners returned total_count 0 and runners []. No existing alternate machine with a verified adequate native display and quiet host was found. The local Mac still has no mounted /Volumes/spud-ext2, AC lowpowermode is configured to 1, data volume has about 10 GiB free at 98% capacity, and 1/5/15-minute load was 5.84/8.79/9.27. No local builds or gate were run.

To resume: provide a mounted writable approved external scratch volume and task-specific TMPDIR, UV_CACHE_DIR, and CARGO_TARGET_DIR, with a per-worktree SwiftPM scratch path as needed by the existing harness. Keep final unique measurements outside disposable scratch. Use an unlocked logged-in native GUI session with an actual display large enough for the fixed window, matching 1200 by 820 viewport and DPR in both engines, Low Power Mode off, AC power, and no competing heavy jobs. Verify actual visible pages and frame cadence before the full run. Run the pinned harness with all cases, one warm-up pair and five measured alternating pairs, retaining metadata, samples, summaries and host/foreground evidence. Inspect every summary verdict; the harness process alone does not fail for performance failures. Thresholds remain every judged pair below 1.3x, with the existing under-5-ms rule. For release qualification, repeat against the eventual published 0.17.0 runtime with its wheel identity recorded. Signed-release and owner acceptance checks remain separate. The documentation-only correction in PR #1058 at d85759896afdc51a8277e3ad791f50d786a3b9f5 does not change the tested native/harness code.

2026-12-04 hosted WebKit candidate rehearsal completed at https://github.com/jlevy/metabrowser/actions/runs/47470979859 with the unchanged five alternating measured pairs and one warm-up per case on exact a9685d185fa591f4a9011fcf1ff633c82c01df51. Authenticated 21 members in artifact https://github.com/jlevy/metabrowser/actions/runs/47470979859/artifacts/15913241859, ZIP SHA256 27c235bbd9a898c1a787f024d307dd486319a539f2709bec39175d6a6e6829b2. All 156 samples complete, foreground, unlocked, 1200×820 and DPR 1. The gate failed 69 metrics across nine required cases. Binary-32 MiB post-response first layout is 1.72–2.28× Chrome over five pairs, medians 920 vs 467 ms. Minified Source is 2.26–3.88×, medians 1,257 vs 383 ms. Host 1-minute load rose substantially on three virtual cores during measurement. This locates native-vs-Chrome gaps on that host and does not causally compare product release versions. Native performance remains pending under unchanged thresholds. Astra analysis of renderer and instrumentation mechanisms underway.

2026-12-04 minified Source phase isolation: run 47478442025 completed one warm-up and five original pairs with all samples retained on exact instrumentation head 20e70029e5efcc9772da54c9f4a6079fe7b09a86. Artifact 15915443681 SHA-256 2b87bf066dee7193aa27cd5aaaa0b3ee8e7814d9a87cc669f4ed630b2500927f, all 21 listed member hashes verified. WebKit median response-end-to-fetch-continuation was 885 ms (806–1027) versus Chrome -93.7 ms (headers can arrive before the response ends). The delay preceded text-kind preparation and renderer entry. Escaping plus HTML assignment was 79 ms WebKit versus 84.9 ms Chrome, and synchronous forced layout was 164 ms WebKit versus 317.5 ms Chrome. Host load was high and application activity was not measured in each attempt. Test foreground activation as a separate mechanism. Preserve the failed thresholds and leave the native gate open.

2026-12-04 actual foreground A/B: hosted run 47482877876 kept all 14 captures. All six measured pairs had verified inactive A and actual active/key/driver-owned foreground B, with identical settling. Artifact 15917109132 ZIP SHA-256 0f7333addd1bc6371c6a9f9427f679ddfdead344019d66e18abbe2234a247a8a. The median paired B−A difference was −10.5 ms from reported response completion to the fetch continuation, +138 ms from rAF to its queued task and −27.5 ms from response completion to layout. Actual foreground activation does not account for the roughly one-second opening gap on this runner. Plan the separate same-origin bare JSON, same content with layout and app controls to distinguish scheduling from renderer and module work. The stock native gate remains open.

Hosted Chrome readiness 47484432961 authenticated artifact 15917866068 ZIP SHA-256 9fdf300eeef05fe152e3fe82ad854eab51e33c441f0bd7e3a2f70ae87438a87e. Two real launches reported the same signed, strictly verified Chrome 158.0.8127.89, revision 1de57fa19722fa6d6841d4f596c394d015580656, JavaScript 15.8.62.31 from the private read-only image. Executable and framework mappings were proven in both launches and the volume detached. Use the pinned identity in a fresh full native stock comparison to prevent the version drift seen in the prior four-host run.

The first exact current gate 47485901178 retained the installed CLI and approved host identity, but its Darwin cleanup fixture stopped before any performance samples. The owned group returned EPERM for a signal-zero probe. The independently reviewed recovery accepts only ESRCH as absence, polls boundedly on EPERM, and keeps actual TERM/KILL permission failures fatal. Retry 47486675451 reached the stock measurement phase without changing product pins, schedule or thresholds. Independently reviewed Source task delivery diagnostic 47487003243 is running on a different host. The existing failed gate remains in the record.

Source diagnostic 47487003243 retained all 21 browser receipts and refused all on the earlier fixed 2,282,096-byte JSON body assumption. Every captured arm reported an identical 2,282,095-byte body and matching fixture and canonical JSON digests. Corrected-count replay is exploratory and does not alter the first verdict. It locates a delayed callback in the app path and delayed script delivery with small execution spans. Retry 47488914324 verifies one untimed actual loopback identity-encoded response before the warm-ups, binds every resource and parsed payload to that receipt, and preserves the exact timed page and six blocks. Independent review and actual candidate HTTP preflight passed. Full native qualification remains separate.

Exact native gate 47486675451 verified all 53 evidence files and 156 complete observations. Stock verdict failed 76 of 116 gated rows across nine cases, including 48 Bytes rows. Independent replay reproduced every verdict with identical signed Chrome identity at both ends. Native print produced document text in an eight-page PDF and both exact file/folder paths reached the app callback with no navigation. Load was above three virtual cores for all full-arm starts, with an engine/order imbalance observed after the existing pre-pilot quiet period. Scope qualification remains open. Reviewed Bytes grouping-only diagnostic 47489879026 has started, and Source callback receipt recovery 47488914324 remains separate. No performance threshold changed.

Completed Source retry retained all 21 observations and six comparable blocks; independent replay reproduced entire summary. App response-end-to-headers resumed 601–1,023 ms later than minimal text mount across the six pairs. Minimal mount plus app each exhibited delayed post-rAF MessageChannel and timer callbacks without delayed microtasks. This does not isolate the script queue or actual paint. The same-request asset-order-only diagnostic 47491463935 is running. Completed Bytes comparison retained all 14 observations and lowered final force layout in all six pairs (614→402 ms medians, paired median ratio .640) with equal content/geometry and lower median scroll work. One opening force measurement worsened. Test the three Bytes fixtures in both engines before choosing a new production default. Independent native quiet-boundary run 47490825715 keeps stock wheels/Chrome/cases/thresholds and waits once after corpus/index preparation. Existing native gate verdict remains failed.

Quiet-boundary run 47490825715 admitted all 156 observations after waiting for seven samples at or below three load. It still failed 77 of 116 production rows, including 46 Bytes. Load rose from 1.79 to 10.60; quiet startup does not eliminate the observed gap. Source ordering run 47491463935 admitted all 14 observations with six true pairs. Async script attributes saved only 21–25 ms of approximately 618 ms remaining response-to-entry delay and 53.5 ms median navigation-to-frame. No loader change. Bytes cross-engine comparison is staged for independent review, which identified release-independent admission and teardown fixes before any launch.
