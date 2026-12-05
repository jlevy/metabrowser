---
type: is
id: is-01m93n1a5e4h3mz0gd3xxms75v
title: Derive macOS alpha performance release criteria from user-visible latency
kind: task
status: in_progress
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47486675451/artifacts/15919697427
    title: Exact WKWebView gate and all original verdicts
    at: 2026-12-05T17:47:49.570Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-05T17:46:38.125Z
updated_at: 2026-12-05T22:39:58.868Z
started_at: 2026-12-05T17:47:48.960Z
---
Review existing Chrome versus WKWebView architecture comparison, 1.3 ratio and 5 ms noise floor from first principles. Preserve original 76/116 and 77/116 verdicts. Classify every gate row by useful content, interaction, tail stall, correctness, diagnostics and architecture choice. Propose prospective absolute UX limits, same-engine regression controls and how Chrome should inform shell choice. Select independent host/pair counts for decision precision from pilot variance, state inconclusive rules and preserve all planned slots. Coordinate with mb-76nv, mb-gvtw and mb-k2no. No retrospectively changed decision rules.

## Notes

2026-12-05 independent production replay authenticated both fixed summaries from 156 observations each. The inventory covers all 116 production gated rows in each report. It retains 76 and 77 failures and shows 13 verdict changes across runs. Five failing scalar timings in each run were within a 60 Hz frame in every reported WebKit value. All 12 opening rows failed in both. The prospective review separates same-WebKit regression noise and absolute usable-view latency from Chrome parity. Existing thresholds and holds stay in force. Evidence under .bench/cli-0170-final-user-review/native/gate-review.

Independent replay of the archived census gives opening next-frame proxy medians for the five large Source/Bytes workloads of 1.87–3.80s stock and 2.00–2.80s quiet, with positive paired median gaps for each. Treemap 100K moved from 367ms (+129.6ms against paired Chrome) to 232ms (−51.4ms) while both original parity rows still failed. Keep same-engine actual usability, engine selection and diagnostic work separate. Reproduced illustrative exact binomial starts for 0/1/2 misses at 5 percent: 59/93/124 independent starts, not a release threshold. Manifest 51c85d64743c2a7c312de50ee40bea93b193f814ad092c8b81f34abbd642a514.

Absolute paired differences for every archived ratio failure replayed by the exact original reducer. All ratio-crossing pairs in eight failed rows per run were within the illustrative 60 Hz frame. Fifty-five of 76 stock and 49 of 77 quiet failures have a median paired excess of more than one frame, including 12 of 12 stock and 10 of 12 quiet opening rows. Quiet Treemap labels and next-frame proxy were faster at the median, each with one crossing within a frame. The replay does not estimate same-engine noise or actual dropped frames. Manifest 53c5f8e4fdd153d50504e0e2b1afc6a111f5b133ec41649fa735707cb1ec1b3e. Both original holds remain.
