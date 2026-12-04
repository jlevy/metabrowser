---
type: is
id: is-01m90c164k7yv0nj7m73ssxfkz
title: Attribute exp-149 backend progress breach and live tally mismatch
kind: bug
status: in_progress
priority: 1
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T11:11:33.522Z
updated_at: 2026-12-04T11:17:26.943Z
started_at: 2026-12-04T11:17:26.943Z
---
In exp-149 backend pair 4 returned 279.3ms progress latency against a 200ms limit. Pair 1 changed the live ignored-file tally from 174150 to 0 in addition to two expected registry fields. Isolate elapsed-clock corpus effects and request-loop scheduling without rewriting the recorded result.
