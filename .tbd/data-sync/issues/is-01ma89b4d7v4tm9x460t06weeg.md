---
type: is
id: is-01ma89b4d7v4tm9x460t06weeg
title: "PR #1132 A3: Keep controller polling, probes, and filter priority live via active() while extraHolders > 0"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-d2920dc1@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma89b1xfn3n4jd86d9s51qmr
hold: null
hold_until: null
review: null
created_at: 2026-12-19T23:14:10.983Z
updated_at: 2026-12-19T23:38:11.233Z
started_at: 2026-12-19T23:14:11.739Z
closed_at: 2026-12-19T23:38:11.233Z
close_reason: "Fixed in 804114ab8: introduced active() = shown || extraHolders > 0 in createPullsController for live(), wake(), askWhenDue(), setFilter(), start(), setShown(false), and attachSurface() detach; confirmed by test_attach_surface_keeps_polling_and_probes_live_when_hidden."
resolution: null
duplicate_of: null
---
Severity: High. PR #1132 Review A (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6426806366). Where: src/metabrowser/builtin_plugins/github/pulls-panel.js:1250-1262, 2765-2846, 3953, 4160-4178. Introduce active() = shown || extraHolders > 0 and gate setShown(false) teardown on !live().
