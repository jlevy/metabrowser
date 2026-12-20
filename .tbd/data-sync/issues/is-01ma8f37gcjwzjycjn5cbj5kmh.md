---
type: is
id: is-01ma8f37gcjwzjycjn5cbj5kmh
title: "PR #1132 B2: readPrefetch gates on coreLive instead of live || coreLive"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-416ede41@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8f2x0y6t746gn5jwdg4m59
hold: null
hold_until: null
review: null
created_at: 2026-12-20T00:54:43.467Z
updated_at: 2026-12-20T01:02:15.379Z
started_at: 2026-12-20T00:54:58.099Z
closed_at: 2026-12-20T01:02:15.379Z
close_reason: "Fixed in 20d374d75: updated readPrefetch() in pulls-panel.js to gate on (!live() && !coreLive()) || !online() so hidden attachSurface() prefetch watch completes GET pulls-prefetch and emits listedFiles. Confirmed by test_hidden_attach_surface_prefetch_watch_completes_listed_files."
resolution: null
duplicate_of: null
---
Severity: Low. PR #1132 Review B (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6427338145). Where: src/metabrowser/builtin_plugins/github/pulls-panel.js:1316-1318, 3328-3330, 3446-3449. When /pulls triggers prefetchAfterScan() while Pulls tab is hidden (shown === false, extraHolders > 0, warming === false), readPrefetch() checks if (!coreLive()) return; and drops GET pulls-prefetch and listedFiles callbacks.
