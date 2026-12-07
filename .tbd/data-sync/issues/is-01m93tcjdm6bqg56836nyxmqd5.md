---
type: is
id: is-01m93tcjdm6bqg56836nyxmqd5
title: Track intermittent hosted remote-origin checkout fixture failure
kind: bug
status: open
priority: 3
version: 8
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47557490849/job/145791104675
    title: Hosted origin fixture failure
    at: 2026-12-05T19:22:24.395Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47557490849/attempts/2
    title: Unchanged admitted-Git retry passed
    at: 2026-12-05T19:26:05.589Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47719571599/job/146303923952
    at: 2026-12-07T00:13:03.206Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47749443401/job/146398760722
    at: 2026-12-07T04:40:38.595Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91e6gn5fm6ct2sx3z0f44h4
hold: null
hold_until: null
created_at: 2026-12-05T19:20:09.906Z
updated_at: 2026-12-07T04:40:38.612Z
started_at: 2026-12-05T19:22:03.377Z
---
Admitted Git 2.43.7 shard 1 in #1085 run 47557490849 reported a synthetic store acquisition refusal and then KeyError origin in tests/test_source_ref_selector_origin_session.py. The same #1085 contents passed the preceding hosted run. Record whether the unchanged retry and an isolated fixture pass, and retain the evidence for the checkout test harness.

## Notes

Isolated checkout fixture passed in 8.46 seconds on the final tree. Attempt 2 of hosted run 47557490849 passed unchanged. Retain this bug for the intermittent remote-origin checkout fixture itself.
