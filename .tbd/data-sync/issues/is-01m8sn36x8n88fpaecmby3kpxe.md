---
type: is
id: is-01m8sn36x8n88fpaecmby3kpxe
title: CI distribution job's 2-minute timeout cancels on a slow Node download
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-01T20:35:16.008Z
updated_at: 2026-12-01T20:35:16.008Z
---
PR #1003's CI run 46738002445 ended cancelled: the distribution job (.github/workflows/ci.yml, timeout-minutes: 2, sized from a 0.8-minute p90 over 322 jobs) spent 71 s in install_node.sh and was killed in make build; recent successful runs took 51-74 s, so a normal slow download alone exceeds the limit. ci-ok then failed the whole run. Re-measure the job's p95 including Node install and set the limit with the repo's headroom rule (fdu uses ~3x p95, rounded up), or cache/pin the Node download.
