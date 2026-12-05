---
type: is
id: is-01m924vgxh4tmf9zs8rv9veyv3
title: Prevent the WebKit highlight gate from timing pre-highlighted code
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m76qxkrsdmw7gmc6sc0gbvay
hold: null
hold_until: null
created_at: 2026-12-05T03:44:36.783Z
updated_at: 2026-12-05T03:44:49.130Z
started_at: 2026-12-05T03:44:49.128Z
---
The native WebKit highlight benchmark mounts a production pre/code element and yields before measuring. Ambient highlighting can set data-highlighted, causing the timed Highlight.js call to return early. Authenticated run 47470979859 records Chrome YAML timings below 1 ms with 24,652 token spans and JSON at 0.6 ms with 66,556 spans. Measure exactly one fresh invocation under the same attached layout and unchanged gate thresholds. Preserve the failed campaign and other native timing blockers.
