---
type: is
id: is-01mas1s4s3p91znmny67v83v6j
title: A page that did not see a failed refresh end never asks again
kind: bug
status: open
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T11:29:06.851Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T12:05:51.451Z
---
Review of https://github.com/jlevy/metabrowser/pull/1239, 2026-12-26 (real browser; on main too). The header, Activity, Releases and a contributor's profile ask again after a failure only if they read the failure's hold while it stood. So they stay on the failure when the reader leaves while the job is failing and returns after the wait, when GitHub is silent (the job takes 45 s to fail, the page follows it for about 31 s, PROJECTION_MAX_POLLS), or when the server restarts during the job (the header is then blank, with no notice). Fix: leave the ask due when a job ended without success and names no wait, counting each failure's stamp once; when polls run out, keep reading at the store's widening interval. A 40-line trial recovered in the first two cases with one ask each; simulated stuck schedules fell from 269 to 74 of 3000 for the header. A job that dies without a stamp names no wait, so asking again on that alone would loop.

## Notes

Paused 2026-12-26: https://github.com/jlevy/metabrowser/pull/1241 centralizes the same polling and deadlines (createProjectionPoller, fetchWithDeadline in plugin-sdk-views.js), so finishing this first would be done twice. Local WIP b0a8464a9 on work/refresh-3: recovers when the reader was away, the job outlasted the polls, the server restarted, or a job died without a stamp; session tests pass, lint does not (one transcript over its line budget), no browser run.

What any poller must cover:
1. Polls running out, or a failed read, is not the job's end: keep reading at a widening, bounded interval and ask nothing until a read says the job ended.
2. "No longer refreshing" is not success. Success needs a last_refresh that succeeded later than the one in the POST's answer; with neither that nor a hold named, the ask is due again.
3. Count each failure stamp once, "no stamp" included, or a job that dies silently loops.
4. On return, read before judging; do not resume from the old running value.
5. Polls belong to a job, not to a read.
6. A scheduled re-read must not cut off a poll or POST on its way.
7. For contributors, joined means another page's job: its success does not answer this ask, except for a selected lookup.
Stories: tests/dom/github-refresh-hold-lift-session.js, part unheard-jobs, on that branch.
