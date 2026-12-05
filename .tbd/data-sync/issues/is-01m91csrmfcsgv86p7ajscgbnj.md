---
type: is
id: is-01m91csrmfcsgv86p7ajscgbnj
title: Attribute the final CLI first-byte and interaction sampling hold
kind: bug
status: in_progress
priority: 1
version: 36
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47417570076/artifacts/15886431807
    at: 2026-12-04T20:44:14.556Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47425106420/artifacts/15887944746
    at: 2026-12-04T21:15:31.179Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47425750965/artifacts/15891840444
    at: 2026-12-04T21:15:31.183Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47426883223/artifacts/15891565703
    at: 2026-12-04T21:21:29.463Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47442286392
    at: 2026-12-04T23:05:59.556Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47442527152
    at: 2026-12-04T23:05:59.557Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47443168435/artifacts/15897159414
    at: 2026-12-04T23:05:59.557Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47443952084
    at: 2026-12-04T23:06:40.982Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47443952084/artifacts/15898539041
    at: 2026-12-05T00:09:13.732Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1098
    at: 2026-12-05T00:28:13.990Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47454775653
    at: 2026-12-05T00:30:49.970Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47454775653/artifacts/15903223427
    at: 2026-12-05T00:34:07.615Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47455875992
    at: 2026-12-05T00:39:26.326Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47455875992/artifacts/15903934401
    at: 2026-12-05T00:49:28.225Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1099
    at: 2026-12-05T00:55:46.709Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47458590235
    at: 2026-12-05T01:02:43.722Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47458590235/artifacts/15906191628
    at: 2026-12-05T01:04:48.323Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47460597083/artifacts/15905584237
    at: 2026-12-05T01:22:12.247Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47468653478/artifacts/15910701883
    at: 2026-12-05T02:39:06.910Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47470053997
    at: 2026-12-05T02:53:03.244Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
child_order_hints:
  - is-01m91v1expg8g395y8b8x9nx2r
  - is-01m92d6aqrfjc6gqzqc9kqq0vb
hold: null
hold_until: null
created_at: 2026-12-04T20:44:13.326Z
updated_at: 2026-12-05T06:10:19.511Z
started_at: 2026-12-04T20:44:14.151Z
---
Exp-152 has a registered release hold on TTFB pairs 2/3/6 and interaction p95 pairs 4/5. Hard gates and exact documented backend equivalence pass. Navigation timing places most first-byte increase inside server wall time while the rendering stack changed no server path. Prepare preregistered focused diagnosis to split shell metadata executor wait, inventory, assembly and interaction processing/frame timing without modifying release product or admission thresholds.

## Notes

Hosted diagnostic 47426883223 completed all 54 requests on exact exp-152 wheels and corpus. ZIP 15891565703, SHA256 ac9dc1fd7406ae86dd3657635385d8d30b68fa403bf6bb87fc2fc7e744cf71b0, all 33 members verified. First HTTP shell request across three pairs 26.8→25.3, 19.6→7.8, 8.8→14.3 ms. Shell provider read consistently 11 rows, under 0.21 ms CPU. One later candidate 136.2 ms client first byte had only 6.6 ms inside ASGI. Root navigation tally consumed ~64/157/297 ms CPU at rising scan coverage on either product; it occurs after the shell TTFB. Trace isolates HTTP phases but cannot reproduce browser concurrency or explain away the frozen release hold. Earlier Event Timing diagnosis observed processing ≤0.3 ms and presentation-frame attribution on an older candidate. Two retained preflight-only attempts launched no servers. Exact full verification 47417365733 passed.

User requested continuation with the same Astra investigator. Prepare a preregistered exact-wheel headed-browser attribution experiment using reversed release-candidate pairs and interleaved same-wheel control pairs. Reuse the prior exact Chromium endpoint replay and request-scoped server phases. Compare the same trusted gestures, record scan coverage, and isolate an intervention only if the staged evidence warrants it. Keep the existing release comparison and hold unchanged.

Native browser capability verified in run 47443168435, artifact 15897159414, ZIP SHA-256 a1959ea4fb65ea040045132588580aae173d961b2ca5d6af55044f1256b8bf14. Exact original Google Chrome stable version 158.0.8127.88, revision @0cefb18236a23db1ebb6b2bc040fbbaf8cbe759e, admitted 12 trusted clicks including four native events below observer threshold. Prior setup attempts 47442286392 and 47442527152 are retained; neither collected product observations. Full attribution remains separate from release qualification.

Completed headed-browser campaign 47443952084, artifact 15898539041, ZIP SHA-256 667f87b999cd9e9d851eaf9a192e00b58e5b48b1ca28ba3a785a48f8426ce76b. All 501 listed hashes, 8 server arms, 16 captures and 16 fixed native populations verified. Startup A/B first bytes reversed direction (19.5→9.8 and 13.0→20.2 ms); identical candidate runs ranged 7.7–29.9 ms. Startup observer p95 reproduced the candidate increase in both orders (16→24 and 16→32 ms); full native p95 17.206→25.021 and 16.909→31.224 ms. First-24 native p95 nearly tied (15.844→16.181, 15.398→15.790). The candidate's selected p95 clicks occur near the end (66/69 and 75/75), with 24.815/31.130 ms after handling, 0.031/0.017 ms handling. Late 266.7 ms nominal spacing appears in both wheels, as do multiframe clusters. Phase sweep under preparation as a separate diagnostic. Exp-152 remains held.

The reviewed cadence driver, run 47454775653 at 33a3fc2bc9256ffb4dfe8db5715ae2a28cf285ea, stopped at corpus identity preflight before capability or any server arm. Authenticated artifact 15903223427, ZIP SHA-256 b76dbbe2d908c268012a06f84e4e233343211d3d33b4e05c5b2dd1173d770c7e, verifies 67 members and zero observations. The full fingerprint includes fresh entry mtimes and the launch marker includes device/inodes. These are useful within one corpus lifetime but cannot equal historical filesystem IDs on a new runner. Preserve the failed archive and correct only corpus admission, with verified historical generator and locks and current-run mutation detection. Schedule, wheels, Chrome revision, interpretation and release hold remain fixed.

Browser attribution evidence PR 1098 merged at 14a5a9372f5a9bd107e2cb2f7b400827e749cdd1 after exact-head CI 47454484873 and two finding-free Astra reviews. Main 47455340532 passed. Corrected cadence run 47455875992 at 28f355ae3fde4d6477132f5de9dab7ef0c945011 retained four arms, and stopped when Chrome temporary profile cleanup reported ENOTEMPTY after raw evidence was written for arm 5. Artifact 15903934401, ZIP SHA-256 a02b01c317786dea2cefafeb6f06c890a94e7aea5c5e550735eb6f404dd8e05e, all 294 listed member hashes verified. Arm 5 replay is descriptive, arms 6–8 have no data. Independent replay confirmed all five analyses and no reproduction of a phase-spread intervention. Candidate stock R .931 and swept R .965 (16/17 in one quartile), with phase-fit refusal on both swept control traces. No replacement captures and existing release hold remains.

Synthetic-only post-move calibration 47458590235, head 412f2c36dfee6036812f7db53648588545512bef. Artifact 15906191628 ZIP SHA-256 ad87b75ee299bbc510e5d9a513b5a29f8f9ba146c0b13e2598691762a80154ed. Verified 60 listed members, plus root and pinned nested source SHA manifests, and both completed 17-click captures. Move-to-press offsets were realized, and approximate time from move acknowledgement to native click grew from 1.417 to 15.903 ms across the varied offsets (fixed condition 0.904 ms). Mean native click spacing 249.949 vs 249.895 ms. No runner or browser cleanup failure. The test refused phase inference as designed because late frame-fit residual p90 was 3.628/3.417 ms against the preregistered 3 ms limit. This calibrates command timing only, has no Metabrowser captures, and cannot change exp-152 or justify a candidate fix. No replacement captures.

Cadence evidence PR 1099 merged at 49b0b47c0d0f731591f7716def6d434553210395 after three finding-free Astra reviews. Exact PR CI 47457765978 and full main CI 47458942283 passed. No production runtime changes since the measured candidate.

Final synthetic frame-source observability run 47460597083, pinned driver d4c7ae9c34fe9b9ba27b313bb7cc2bded2989572, retained both 17-click populations with clean browser teardown. Artifact 15905584237 ZIP SHA-256 a802b84b5694dc76431d001afadc91cc7c7b2c74d053a1e8be998c682803e6b2, all 82 listed member checksums passed. Both presentation fits still refused. Passive cc tracing retained 241 renderer Scheduler::BeginFrame records per condition with explicit frame times and intervals, but every scheduler record serialized source_id as 0 while renderer AnimationFrame reports 4294967296. An exact source join is unavailable in this representation. Replay independently reproduces both refusals. The legacy trace cannot establish click frame phase or justify a candidate change. No further replacement captures. To resume causal testing, a separately validated full-width compositor source clock would be needed. Exp-152 remains blocked.

Parallel read-only Astra follow-up on the authenticated .88 artefact found full-width source and sequence in PipelineReporter. Its begin timestamp corroborates the scheduler frame timestamp, but consecutive reporter ticks bracket only 16 of 17 native clicks in each condition and the payload has no explicit interval. Existing calibration verdicts stand. A separate runtime audit found the root Files load and tally logic unchanged and no row-flash animation in the retained startup budget traces. New Files SVG icon translations are one isolated, unproven rendering hypothesis, not a fix or qualification.

Compared the earlier passing 0.17.0 wheel source 3de43c92c72bdee07e7ae52a1a3a46b286cb5790 directly with held source 9a462dbf8d2407302185bd78c51c0beaaee5361c. app.js Git blob and Python/npm dependency locks match. The suggested Files SVG translations already exist on the earlier source. Production delta is confined to diff/GitHub plugin code, Markdown projection, and 11 CSS lines for inline PR chips. Four preserved product startup network traces request no GitHub/diff plugin assets or Mermaid. The earlier and final qualification runners were different CPUs, so their timings do not isolate the delta. Prioritize a same-host, order-reversed comparison of the two exact 0.17.0 wheels, with same-wheel variability as a control and equal startup work/late-click populations, over toggling a style shared by both. This is a diagnostic design, not release qualification or a cause claim.

User requested autonomous statistical qualification and 20-minute checkpoints, then a final user review of both products. Prepare CLI and macOS only. App signing, notarization, release tags, and publication are reserved for after review. Statistical follow-up uses fixed randomized triplets of published 0.16.0, pre-final 3de43c9, and held 9a462db, with same-wheel controls. The measurement protocol and formal review are in progress. An isolated wheel preflight reproduced all three pinned bytes (47468653478, 15910701883, ZIP SHA-256 07cb39ce7a6b4ec173ecdaeb71188e36162a346953d1c9f5ca7add2876d09771). Verified all 10 visible payload files. The uploader omitted two generated wheel directory .gitignore files. No timings collected in preflight. Existing hold remains.

Preregistered diagnostic launched after independent review, workflow 47470053997 at 719e7f6e1574b4d6b23bdcc7a170b65188d1b7d9. Frozen launch manifest ed9343f116dcd06ef60c1e20e76007f17c8edcbd7ffa0e297a4ea617b976bf35, runner manifest 36882b0306641de7d252d7efc0edc73b9aad7c9faca3fe43253d93131d086804, analysis manifest 8b8551b45046fc3acbd3e925e7bc1724876be560359f3e82773831d7beb758fd, schedule 8012c2b5581ee42f56987cb457a0e87a6349d88f6bc02f899e9e09b0101d0108. Eight fixed hosts, 128 triplets, 32 same-wheel controls, 448 scheduled captures. Four simultaneous intervals. No adaptive stopping/replacements or interpretation before original attempt completes. Use .bench/cli-0170-statistical-results/collect.sh to verify all eight immutable artifacts and apply the reviewed analyzer once. Original release hold stands.

Readiness recovery launched as original attempt 1 at https://github.com/jlevy/metabrowser/actions/runs/47470705044, instrumentation commit 8c39c2cf2685c793c9f72fd0ad0711b27824d6f8, launch receipt SHA-256 7a80d9c5abc45b136fda9d1b8a67ccf91df5c8d875f1afc6ede1e76573384ba8. Independent review verified all 448 slots in the original attempt were unrun and all 176 artifact-member hashes matched. The readiness-only fix accepts the pinned uv version's platform annotation. The 128 triplets, 32 controls, eight hosts, frozen analyzer, and release hold carry forward unchanged.

Fixed campaign 47470705044 completed all 448 slots. Authenticated all eight original run ZIPs and 12,663 member hashes. Frozen report SHA-256 f7f6a29ed0ad9c123111986d164fde4b1d342eb85d6c584bb7ee78ebe9a7a708; independent Astra replay and raw-pair recomputation matched. Held/published p95 0.910× (0.810–1.023), TTFB 0.982× (0.855–1.129), n=117. Held/earlier p95 0.911× (0.817–1.016), TTFB 1.031× (0.904–1.176), n=116. These are descriptive because h04 retained 1 control versus 2 required (25 total). The intervals include parity and lie inside the practical margin. All four preregistered decisions remain null. One retained absolute stylesheet miss occurred on published control h08-u13-s1 (81.2ms vs75); no admitted held hard miss. No exp-152 waiver. Initial review evidence at .bench/cli-0170-final-user-review/cli-statistical-evidence.md.

Exact refusal analysis from retained stock stdout: 21 Chrome profile rmtree ENOTEMPTY after raw write (including 2 h04 controls), 2 trusted-count mismatches before raw write (including 1 h04 control), 3 loader-coverage refusals below the fixed 80% requirement. Correct teardown under mb-9oa8 with unchanged measurement and validation, verify it separately, then freeze a new prospective experiment; do not reconsider the old admissions.
