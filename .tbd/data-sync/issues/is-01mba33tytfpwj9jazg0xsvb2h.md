---
type: is
id: is-01mba33tytfpwj9jazg0xsvb2h
title: "PR #1442 A8: Evaluate doctor.py SoftSchema pure mode detail row for SOFTSCHEMA_PURE_YAML / install method"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-20c11f39@spud10.local
labels: []
dependencies: []
parent_id: is-01mba1dym7gpyne3af8wkyn44c
hold: null
hold_until: null
review: null
created_at: 2027-01-02T02:19:31.154Z
updated_at: 2027-01-02T03:00:25.836Z
started_at: 2027-01-02T02:20:08.047Z
closed_at: 2027-01-02T03:00:25.836Z
close_reason: "Declined: softschema.yaml_parser_reason is private (softschema._portable, not in softschema.__all__), checking SOFTSCHEMA_PURE_YAML alone cannot distinguish clib installed vs absent, and cli-doctor.tryscript.md intentionally pins SOFTSCHEMA_PURE_YAML=1 from a checkout."
resolution: null
duplicate_of: null
---
Severity: Low (Suggestion). PR #1442 Review A (https://github.com/jlevy/metabrowser/pull/1442#pullrequestreview-6587445102). Location: src/metabrowser/cli/doctor.py:397-401. Evaluate consulting softschema.yaml_parser_reason() or SOFTSCHEMA_PURE_YAML.
