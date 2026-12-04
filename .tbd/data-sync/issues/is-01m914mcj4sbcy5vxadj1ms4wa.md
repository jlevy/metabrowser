---
type: is
id: is-01m914mcj4sbcy5vxadj1ms4wa
title: Attribute the KPress startup stylesheet hard-budget miss in CLI qualification
kind: bug
status: closed
priority: 1
version: 6
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47391479144/artifacts/15873456325
    at: 2026-12-04T18:21:52.294Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1082
    at: 2026-12-04T18:57:25.481Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m917v8yyktwtyc5wekrbjc3a
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T18:21:28.513Z
updated_at: 2026-12-04T19:29:51.241Z
started_at: 2026-12-04T18:21:51.807Z
closed_at: 2026-12-04T19:29:51.240Z
close_reason: "Merged #1082 at 3de43c92c72bdee07e7ae52a1a3a46b286cb5790 after exact CI and five reviews. The stamped token stylesheet is prepared once; installed-browser release qualification continues in mb-e0id."
resolution: null
duplicate_of: null
---
Installed CLI 0.17.0 exp-150 candidate pair 8 reported 77.3 ms server time on the fingerprinted KPress style-tokens.css response against the 75 ms hard budget. Locate the cost in the static response path versus shared runner scheduling, retain exact timing evidence, and land a focused correction only if evidence supports it. The browser first-byte recurrence is tracked separately in mb-nqy0.
