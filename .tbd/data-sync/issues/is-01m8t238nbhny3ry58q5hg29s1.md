---
type: is
id: is-01m8t238nbhny3ry58q5hg29s1
title: "PR #1003 B10: move 0.2's golden-name half and the CI-selection test to 1.5"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t22mq9gdcqky1tgmmcz068
hold: null
hold_until: null
created_at: 2026-12-02T00:22:29.290Z
updated_at: 2026-12-02T00:58:24.604Z
started_at: 2026-12-02T00:22:33.062Z
closed_at: 2026-12-02T00:58:24.604Z
close_reason: "B10: fixed in 1f573a6a8: 0.2 keeps the conformance half; the golden-name half and test_ci_selects_every_provider_but_the_default move to 1.5 (f3b17e199 alone). Dispositions: https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7331161938"
resolution: null
duplicate_of: null
---
Review B on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7329485250), B10, suggestion. Keep 0.2's conformance half before 0.3-0.6; move the [PROVIDER] patterns, the per-provider pin golden, and test_ci_selects_every_provider_but_the_default (f3b17e199, top commit only) to step 1.5.
