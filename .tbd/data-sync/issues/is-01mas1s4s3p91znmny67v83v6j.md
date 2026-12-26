---
type: is
id: is-01mas1s4s3p91znmny67v83v6j
title: A page that did not see a failed refresh end never asks again
kind: bug
status: in_progress
priority: 2
version: 2
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T11:29:06.851Z
updated_at: 2026-12-26T12:05:51.451Z
started_at: 2026-12-26T12:05:51.451Z
---
Review of https://github.com/jlevy/metabrowser/pull/1239, 2026-12-26 (real browser; on main too). The header, Activity, Releases and a contributor's profile ask again after a failure only if they read the failure's hold while it stood. So they stay on the failure when the reader leaves while the job is failing and returns after the wait, when GitHub is silent (the job takes 45 s to fail, the page follows it for about 31 s, PROJECTION_MAX_POLLS), or when the server restarts during the job (the header is then blank, with no notice). Fix: leave the ask due when a job ended without success and names no wait, counting each failure's stamp once; when polls run out, keep reading at the store's widening interval. A 40-line trial recovered in the first two cases with one ask each; simulated stuck schedules fell from 269 to 74 of 3000 for the header. A job that dies without a stamp names no wait, so asking again on that alone would loop.
