---
type: is
id: is-01m8weh88b5pr3pnavv62fdf8c
title: "CI: the 3.14t unit shards outgrew timeout-minutes 7 (276-435 s against a 420 s limit) and are cancelled near the end"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/archive/plan-2026-11-16-fast-ci.md
labels: []
dependencies: []
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
review: null
created_at: 2026-12-02T22:38:19.401Z
updated_at: 2026-12-27T15:54:43.910Z
closed_at: 2026-12-27T15:40:35.641Z
close_reason: "Completed or superseded on origin/main by #499, #504, #669, #1031, #1151, #1157, #1165, and #1166 (plan-2026-12-23-fast-ci-and-release-engineering.md)."
resolution: null
duplicate_of: null
---
ci.yml's unit job sets timeout-minutes: 7 from a 299 s longest job (run 45066732637). On 2026-12-02 the 3.14t shards of the last 30 CI runs took 276-435 s; many exceed 360 s, and those near 420 s are cancelled with every test passing so far (e.g. run 46980758118 unit (3.14t, 2/2) cancelled at 97% after 435 s; main run 46954712245 unit (3.14t, 1/2) cancelled at 420 s, turning main red). Other interpreters' shards finish well inside the limit. ci.yml's header names the remedy when a limit trips: another shard on 3.14t (or for the unit tier) or a cheaper slow test; take times again with make ci-report and re-derive the limit from the new 90th percentile. Re-deal devtools/shard_weights.json if the split changes.
