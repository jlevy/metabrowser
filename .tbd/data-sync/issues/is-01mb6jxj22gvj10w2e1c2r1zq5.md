---
type: is
id: is-01mb6jxj22gvj10w2e1c2r1zq5
title: Make website films and stills reproducible from local captures without publishing
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-30-metabrowser-website.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1382
    title: "codex/metabrowser-website-recordings above #1365"
    at: 2026-12-31T17:55:25.461Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01mb5f3zghtpbhrdvdz94vtpkc
hold: null
hold_until: null
review: null
created_at: 2026-12-31T17:38:44.913Z
updated_at: 2026-12-31T19:35:23.317Z
started_at: 2026-12-31T17:39:23.152Z
closed_at: 2026-12-31T18:05:32.548Z
close_reason: "Implemented and verified local scene capture, input checks, poster export and complete website media rebuild in #1382 above #1365. Rebuilt the seven clips, walkthrough and posters byte for byte. Both PRs passed CI. No release assets were uploaded."
resolution: null
duplicate_of: null
---
Stack the local recording and rebuild workflow on #1365. Provide one command to rebuild the gallery and walkthrough, a fast screenshot path, and early input checks. Keep all video files, raw takes and publication outside this PR. The demos release remains the intended later host.

## Notes

Implemented declarative website/clips.yml manifest, step-anchored website/film.py with --check preflight, hardened capture.mjs with --corpus and hygiene assertions, and unit tests in PR #1387 (stacked on #1386).
