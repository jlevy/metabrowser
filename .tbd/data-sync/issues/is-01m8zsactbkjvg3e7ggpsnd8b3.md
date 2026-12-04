---
type: is
id: is-01m8zsactbkjvg3e7ggpsnd8b3
title: Fix Chrome link-card assertion when optional file size arrives after first paint
kind: bug
status: in_progress
priority: 1
version: 5
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47274734486/job/144845757567
    at: 2026-12-04T05:44:43.049Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1069
    at: 2026-12-04T05:50:35.210Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47276718475
    at: 2026-12-04T05:50:35.211Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47276751764
    at: 2026-12-04T05:50:35.211Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T05:44:32.331Z
updated_at: 2026-12-04T05:50:35.211Z
started_at: 2026-12-04T05:44:42.696Z
---
Main CI run 47274734486 Chrome 3.14 shard 2/5 failed because firstRest asserted optional size on the initial card. The intended card contract displays the file destination at its tooltip deadline and can enrich after that. Verify whether metadata arrives and adapt the test to assert both states without weakening eventual enrichment or timeout checks.

## Notes

Main Chrome first rest shows the correct destination at 552 ms within the 550–1025 ms window. Two later rests show 8 B. Existing tooltip design and regression tests explicitly keep an open tooltip stable, including when optional metadata arrives after first paint. Update Chrome evidence to assert first-rest identity/timing and require file size on the next bounded rest when metadata is ready, preserving both fixtures and runtime behavior.
