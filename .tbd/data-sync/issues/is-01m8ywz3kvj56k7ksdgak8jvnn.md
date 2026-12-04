---
type: is
id: is-01m8ywz3kvj56k7ksdgak8jvnn
title: Qualify Metabrowser CLI 0.17.0 against 0.16.0
kind: task
status: in_progress
priority: 2
version: 11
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
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8yztqrq5p96cqbd8e4pjz1v
hold: null
hold_until: null
created_at: 2026-12-03T21:29:02.330Z
updated_at: 2026-12-04T04:17:14.882Z
started_at: 2026-12-03T22:15:03.848Z
---
After the intended changes land, run and record the required candidate vs published CLI 0.16.0 performance comparison and regenerate the report. Assemble the release changelog and confirm the exact candidate passes make verify and CI before obtaining release commit and notes approval. The first macOS alpha follows qualification against the latest published CLI.

## Notes

Release-readiness check after #1067 (audited DOMPurify) and #1066 (origin-backed ref chooser) landed. Current main 65ea80cf3373a70337046cc2d6d02d1064650d2f is green in 47263766048 and its exact tree passed full make verify in 47257640270. The audit blocker mb-eb0l is closed. The v0.17.0 tag is absent and PyPI still lists 0.16.0 as latest.

The last approved installed performance comparison, exp-146, qualified older source 69d2381018f81f669f5ec5c80e8721892a96a436. Qualify a fresh wheel from current runtime against the published 0.16.0 control and commit the experiment report. Since #1057, three release fragments accumulated: mb-5c5j for chooser layout, mb-89r8 for chooser refresh, and mb-eb0l for the sanitizer. Assemble them into the existing unreleased 0.17.0 entry and correct its older 3.4.18 wording. Qualify the final release-prep tree, pin the exact release SHA and notes, and obtain the repository’s exact-release approval before tagging. The separate native app release is downstream of the published CLI.
