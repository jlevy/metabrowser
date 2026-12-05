---
type: is
id: is-01m924vgxh4tmf9zs8rv9veyv3
title: Prevent the WebKit highlight gate from timing pre-highlighted code
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1100
    at: 2026-12-05T04:37:25.711Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47478270178
    at: 2026-12-05T04:37:25.712Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m76qxkrsdmw7gmc6sc0gbvay
hold: null
hold_until: null
review: null
created_at: 2026-12-05T03:44:36.783Z
updated_at: 2026-12-05T05:02:53.847Z
started_at: 2026-12-05T03:44:49.128Z
closed_at: 2026-12-05T05:02:53.846Z
close_reason: "Merged #1100 at b2920cd4. Exact PR CI, senior and dedicated reviews, full make verify and WebKit harness tests passed. Native engine qualification remains tracked under the parent."
resolution: null
duplicate_of: null
---
The native WebKit highlight benchmark mounts a production pre/code element and yields before measuring. Ambient highlighting can set data-highlighted, causing the timed Highlight.js call to return early. Authenticated run 47470979859 records Chrome YAML timings below 1 ms with 24,652 token spans and JSON at 0.6 ms with 66,556 spans. Measure exactly one fresh invocation under the same attached layout and unchanged gate thresholds. Preserve the failed campaign and other native timing blockers.

## Notes

Focused two-file diagnostic patch on codex/native-highlight-probe-freshness. Exact production-probe/vendor regression reproduces the competing highlight and missing refusal/cleanup on original source, and the fixed 43-test WebKit harness suite, strict checks and Biome pass. Independent Astra review found no outstanding issues. Full hosted project check on all three independent reviewed patches is running at https://github.com/jlevy/metabrowser/actions/runs/47476227784. Original WebKit campaign remains a failure.
