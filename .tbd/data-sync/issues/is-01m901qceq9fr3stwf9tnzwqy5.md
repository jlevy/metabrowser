---
type: is
id: is-01m901qceq9fr3stwf9tnzwqy5
title: Remove repeated plugin stylesheet probes from the browser shell
kind: task
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T08:11:26.550Z
updated_at: 2026-12-04T08:11:38.246Z
started_at: 2026-12-04T08:11:38.246Z
---
Measure the released browser shell on current main, avoid repeated plugin stylesheet filesystem probes by using the asset stamp, and verify that live and unstamped plugins still see stylesheet changes. This is diagnostic work separate from release qualification.
