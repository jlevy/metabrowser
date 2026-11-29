---
type: is
id: is-01m8m9kahcjcf9dp11g4j1659c
title: "CI flake: GitHub action archive downloads exhaust the golden job deadline during runner setup"
kind: bug
status: open
priority: 3
version: 1
labels:
  - ci
dependencies: []
created_at: 2026-11-29T18:38:08.936Z
updated_at: 2026-11-29T18:38:08.936Z
---
On main run 46295690455, job 141449090052 (goldens and serial 3.14, 3/3) spent four minutes in Set up job. GitHub retried the pinned setup-uv repository archive twice after 100-second codeload HTTP timeouts. The job then installed and began the golden tests, which reported passes until the job deadline cancelled them. Rerun the failed job once on the same main commit. If it repeats, quantify action preparation time across runner jobs before changing the workflow budget or action setup. Evidence: https://github.com/jlevy/metabrowser/actions/runs/46295690455/job/141449090052
