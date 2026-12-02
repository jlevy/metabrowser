---
type: is
id: is-01m8ts675za79kdyegk0tjxa1y
title: "CI: a runner went silent mid-step: no log, cancelled at 10 min past a 5-min job timeout"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-02T07:06:03.326Z
updated_at: 2026-12-02T07:06:03.326Z
---
Run 46828053233 (PR #1014, head 14f690d13, docs-only over #989): job 'goldens and serial (3.13, 1/3)' started 'Run the goldens' at 06:54:42Z and was cancelled at 07:04:25Z. The job's timeout-minutes is 5, which the runner enforces, so a test hang would have ended at ~5 min with its log uploaded. Instead the log blob is missing (BlobNotFound) and the annotation reads 'exceeded the maximum execution time of 5m0s' only at 10 min: the hosted runner (GitHub Actions 1000277393) stopped reporting, and GitHub cancelled the job when it lost contact. The same shard passed in 3m8s on #989's tree. Watch for a recurrence; if it repeats on one shard, look for that shard exhausting runner memory or disk.
