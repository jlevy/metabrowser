---
type: is
id: is-01m93tcjdm6bqg56836nyxmqd5
title: Track intermittent hosted remote-origin checkout fixture failure
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m91e6gn5fm6ct2sx3z0f44h4
hold: null
hold_until: null
created_at: 2026-12-05T19:20:09.906Z
updated_at: 2026-12-05T19:22:03.378Z
started_at: 2026-12-05T19:22:03.377Z
---
Admitted Git 2.43.7 shard 1 in #1085 run 47557490849 reported a synthetic store acquisition refusal and then KeyError origin in tests/test_source_ref_selector_origin_session.py. The same #1085 contents passed the preceding hosted run. Record whether the unchanged retry and an isolated fixture pass, and retain the evidence for the checkout test harness.
