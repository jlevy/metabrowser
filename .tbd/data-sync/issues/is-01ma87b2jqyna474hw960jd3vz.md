---
type: is
id: is-01ma87b2jqyna474hw960jd3vz
title: "PR #1130 A9: Include is_root in PresentDryRun refusal JSON doc comment"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-b5b5500d@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87afha714qvzse5xzwx9yf
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:39:11.958Z
updated_at: 2026-12-19T22:47:17.831Z
started_at: 2026-12-19T22:39:57.382Z
closed_at: 2026-12-19T22:47:17.831Z
close_reason: "Fixed in 23f52e94a: added is_root: null to PresentDryRun refusal JSON doc comment; confirmed by swift test."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: apps/macos/Sources/ShellCore/Folders/PresentPlan.swift:273. Add '"is_root": null,' to the refusal JSON example.
