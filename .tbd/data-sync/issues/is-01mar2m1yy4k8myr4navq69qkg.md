---
type: is
id: is-01mar2m1yy4k8myr4navq69qkg
title: Widen the wait between automatic GitHub asks while GitHub keeps failing
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T02:24:34.269Z
updated_at: 2026-12-26T02:24:34.269Z
---
Seen 2026-12-26 with https://github.com/jlevy/metabrowser/pull/1237: a visible page asks once a minute for as long as GitHub fails, with no growth in the interval, and the notice gives way to the loading mark at each attempt, so the list shifts once a minute. The backoff is the server's and fixed per source.
