---
type: is
id: is-01m8qfz1hrmq6tsf2xdfqw245h
title: "gui-demo: native scroll latencies read 10 s in a 26 s take"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-01T00:27:07.699Z
updated_at: 2026-12-01T00:27:07.699Z
---
In the native take of quick.md that passed (26.5 s), both scroll steps record first_change_ms about 10240 and ready_ms about 10300-11400, longer than the gap between the steps. The settled wait's mark or the page's wheel times are likely misread for native wheel events (Drive.swift wheel). Find which, so the latency report is true.
