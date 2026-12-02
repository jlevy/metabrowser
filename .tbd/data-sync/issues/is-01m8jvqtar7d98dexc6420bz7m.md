---
type: is
id: is-01m8jvqtar7d98dexc6420bz7m
title: Run exact hosted full verify for Values pagination bugfix
kind: task
status: closed
priority: 1
version: 4
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-29T05:16:41.672Z
updated_at: 2026-11-29T06:03:38.239Z
started_at: 2026-11-29T05:16:54.050Z
closed_at: 2026-11-29T06:03:38.238Z
close_reason: "Corrected Values source d94aaccadd39d34ea5c6833b235ea9aa33bc5855 passed hosted full make verify on attempt 1: run 46229172652, job 141240889841, driver head 215227f7bdcbd3d51ded6fb7efe6abe73b02d66e, duration 32m37s. https://github.com/jlevy/metabrowser/actions/runs/46229172652 . Own job log proves exact checkout and literal make verify; all job and cleanup steps succeeded. Unit 11209 passed/72 allowed skips/1 xfailed; serial 78 passed/1 allowed skip; Chrome 93 passed with 89 starts/0 start failures; all 167 golden files/1234 commands passed, including structured Values paging/disclosure and corrected embedded Markdown interaction goldens. Locked npm audit 0 vulnerabilities/Python 70 packages clean; sdist, wheel and isolated installed-wheel CLI/API smoke passed for source-built 0.15.0.dev11+d94aacc. Superseded dadef6db run 46228786717 was explicitly canceled before this corrected source. Durable full log/workflow/run/history/checksum manifest: /Volumes/spud-ext2/worktrees/metabrowser-values-full-verify/attic/values-hosted-full-verification-d94aacca/manifest.json ; SHA256 d617ea9fb478e43d8d3a80e4e28fb46869c0cb936ef4a75c4eb724a0c61224b1. Only isolated verification workflow authored; no product/main/native/tag/release or other workflow-branch mutations."
resolution: null
duplicate_of: null
---
Prepare only an isolated Values verification worktree and single-job driver copied from verified f53d0b82ce1181b1f61dec5716908a5e3bce2566. Wait for the coordinator final remote-matched codex/values-branch-pagination source SHA before pinning, committing, pushing or launching. Then run the exact full make verify job, report run ID immediately, watch complete result and preserve durable evidence. No product, main, stable tag, existing workflow branch, or native mutations.

## Notes

Corrected Values source d94aaccadd39d34ea5c6833b235ea9aa33bc5855 was verified against PR #959 and remote codex/values-branch-pagination immediately before launch. Active full make verify: https://github.com/jlevy/metabrowser/actions/runs/46229172652 , attempt 1, job 141240889841, verification-only head 215227f7bdcbd3d51ded6fb7efe6abe73b02d66e on codex/values-branch-pagination-full-verify. Sole trusted job remains exactly equal to f53d0b82ce1181b1f61dec5716908a5e3bce2566 under YAML comparison. Only the exact source pin changed. Prior run 46228786717 at dadef6dbbd40419728eb64e5798ee94242fa727d was explicitly canceled by the coordinator after normal PR CI exposed stale embedded Markdown assertions; cancellation completed at 05:23:44Z. The replacement source changes exactly the embedded interaction session and its golden. Normal precommit passed. No product, main, stable-tag, native or other workflow-branch edits. Awaiting full corrected-source conclusion and durable log capture.
