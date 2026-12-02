---
type: is
id: is-01m8s3chqd6ywj42jg434p2gnj
title: Prepare and publish Metabrowser CLI 0.16.0
kind: task
status: in_progress
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46618209107
    at: 2026-12-01T15:25:53.683Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46713919122
    at: 2026-12-01T18:58:32.699Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46768363833
    at: 2026-12-02T00:44:35.537Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m7hhr43k5rc7ytbxg1vx031s
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
created_at: 2026-12-01T15:25:47.627Z
updated_at: 2026-12-02T00:44:35.948Z
started_at: 2026-12-01T15:25:48.361Z
---
After the focused stability changes land, run make verify and the installed-wheel comparison with CLI 0.15.0. Commit the experiment and generated report and assemble the changelog in a guided release-preparation PR. Record the exact green main commit and complete notes for approval. Publish through the existing PyPI workflow, smoke-test the published package, and use it as the minimum runtime for the first signed macOS app.

## Notes

2026-12-01 readiness audit. CLI 0.15.0 is published on GitHub and PyPI. Main-head run 46768363833 at a19555fae failed a Chromium dark-theme assertion. The local stack sidebar and typography follow-up candidates passed focused verification and required full local retries. Qualify the selected stability fixes and exact candidate before running the installed-wheel performance comparison and assembling the guided release-preparation PR. The signed macOS release depends on this CLI publication.
