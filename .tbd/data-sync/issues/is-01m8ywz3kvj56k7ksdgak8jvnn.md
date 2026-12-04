---
type: is
id: is-01m8ywz3kvj56k7ksdgak8jvnn
title: Qualify Metabrowser CLI 0.17.0 against 0.16.0
kind: task
status: in_progress
priority: 2
version: 18
refs:
  - kind: other
    url: https://pypi.org/project/metabrowser/0.16.0/
    at: 2026-12-03T21:31:14.623Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47205281851
    at: 2026-12-03T21:31:14.624Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47209035946
    at: 2026-12-03T21:41:43.530Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1057
    at: 2026-12-03T22:17:23.046Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47216071886
    at: 2026-12-03T22:27:30.865Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47220876652
    at: 2026-12-03T23:05:05.195Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47222677571
    at: 2026-12-03T23:05:05.196Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/a3a2fda4dfe6d92b46799deca42d9a62dbafcd65
    at: 2026-12-03T23:27:23.075Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47226941564
    at: 2026-12-03T23:27:23.076Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/65ea80cf3373a70337046cc2d6d02d1064650d2f
    at: 2026-12-04T04:17:14.548Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47263766048
    at: 2026-12-04T04:17:14.549Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47257640270
    at: 2026-12-04T04:17:14.549Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47265994106
    at: 2026-12-04T04:22:45.791Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47265994106/artifacts/15808818196
    at: 2026-12-04T04:39:31.721Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1068
    at: 2026-12-04T04:45:19.591Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47268756893
    at: 2026-12-04T04:45:19.593Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47268800614
    at: 2026-12-04T04:45:19.593Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47268638637
    at: 2026-12-04T04:45:19.593Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yztqrq5p96cqbd8e4pjz1v
child_order_hints:
  - is-01m8zp96tef05ht3azsjs60nre
  - is-01m8zp9793zgn1wj88fvgajh5t
hold: null
hold_until: null
created_at: 2026-12-03T21:29:02.330Z
updated_at: 2026-12-04T04:51:28.162Z
started_at: 2026-12-03T22:15:03.848Z
---
After the intended changes land, run and record the required candidate vs published CLI 0.16.0 performance comparison and regenerate the report. Assemble the release changelog and confirm the exact candidate passes make verify and CI before obtaining release commit and notes approval. The first macOS alpha follows qualification against the latest published CLI.

## Notes

Release-readiness check after #1067 (audited DOMPurify) and #1066 (origin-backed ref chooser) landed. Current main 65ea80cf3373a70337046cc2d6d02d1064650d2f is green in 47263766048 and its exact tree passed full make verify in 47257640270. The audit blocker mb-eb0l is closed. The v0.17.0 tag is absent and PyPI still lists 0.16.0 as latest.

The last approved installed performance comparison, exp-146, qualified older source 69d2381018f81f669f5ec5c80e8721892a96a436. Qualify a fresh wheel from current runtime against the published 0.16.0 control and commit the experiment report. Since #1057, three release fragments accumulated: mb-5c5j for chooser layout, mb-89r8 for chooser refresh, and mb-eb0l for the sanitizer. Assemble them into the existing unreleased 0.17.0 entry and correct its older 3.4.18 wording. Qualify the final release-prep tree, pin the exact release SHA and notes, and obtain the repository’s exact-release approval before tagging. The separate native app release is downstream of the published CLI.

Owner authorized continuation of preparation. Release notes commit 6a621c74dd12fe768e4dcf68f33f2093d1a4c45a folds the three CLI fragments into 0.17.0 and names DOMPurify 3.5.0 with both applicable advisories. Changelog and app-contract checks and normal commit hooks passed. This branch changes no runtime source. The exact current runtime candidate 65ea80cf3373a70337046cc2d6d02d1064650d2f is under preregistered exp-147, workflow run 47265994106, driver 5c690909ca0d3591203d5349e9f87beea3760ec7. Review the real result before pinning a final release SHA.

Agent Skill smoke rehearsal used policy-eligible skills 1.5.20 (published 2026-07-22T04:35:19.394Z) with yaml 2.9.1, exact UTC npm cutoff 2026-11-20T04:20:14.703Z, no scripts, zero npm advisories, both registry signatures verified and one registry provenance attestation verified. Preflight lock SHA256 fd87654d39716639a146da364cace330d1525864c63199b9f7f33a6fd28eb97f. The copied project-local Skill matched Git blob aefe18cef99f5adfaf7708721535975ad0cfc03c and content SHA256 0b092ba457199fc013d5bef8f04ee4051afd869193ffb9330b5e3fb874a9bfaa. Newer age-eligible installer locks were declined because they include vulnerable tar versions. Recheck and repeat the project-local install from the final approved release source after publication, as required by the release checklist.

exp-147 completed with a performance hold, independently of expected registry metadata differences. Tests met all hard responsiveness gates; the repeated wrong-way metric was top-level navigation time to first byte. Five complete alternating browser pairs, control→candidate milliseconds: 10→13, 9→11, 21→11, 10→19, 12→21. The last two cross the preregistered 1.3× limit and prohibit a retry under the current protocol. Paired median 10→13 ms; observed ranges 9–21 vs 11–21 ms. First row median 159→152 ms and no timing crossing there. Backend row data identical, with only expected registry revision/fingerprint changes, and no backend timing crossings. Keep hold until adjudicated; report evidence without rewriting raw results. ZIP artifact 15808818196 SHA256 75889460a69a9537ae8a776e8258c6c08d3031bccebf23ae168f624fb69b6df2 retained and verified in the worktree's .bench/cli-0170-exp-147/. Independent Astra attribution is in progress. The publication tag still requires explicit approval at the exact source and notes.
