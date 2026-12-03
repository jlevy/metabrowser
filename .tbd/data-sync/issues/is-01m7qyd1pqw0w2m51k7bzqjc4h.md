---
type: is
id: is-01m7qyd1pqw0w2m51k7bzqjc4h
title: "Chrome flake: nav reveal 'a changed file clicked: its row stays in view' on the Pulls tab ends with the row out of view"
kind: bug
status: open
priority: 2
version: 7
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47045318314/job/144043651998
    at: 2026-12-03T05:57:15.913Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47045318314/attempts/2
    at: 2026-12-03T06:13:25.668Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-11-18T18:23:44.853Z
updated_at: 2026-12-03T06:13:26.045Z
started_at: 2026-12-03T05:57:10.595Z
---
Main's CI at 3c864fe88 (#562's merge), chrome (3.13, 1/4): tests/test_nav_reveal_chrome.py failed phase 'a changed file clicked: its row stays in view' with {tab: pulls, address: /pull/106/files/src/app/plugins/github/mod_040.py, row: {selected: true, inView: false, at: [1537,1561,108,674,48], clip: null, travelling: false}, focusInNav: true}. The row's top is 1537 px in a 674 px pane: it is selected but never scrolled into view. A different phase from mb-551m (#556, a long folder's page by its address). Find what scrolls the pull request's changed-files tree after a click and why it didn't here.

## Notes

The same phase failed on main 92c47ecd in Chrome 3.12 shard 3/5, run 47045318314, job 144043651998. Selected PR fixture file mod_040.py ended below the viewport with inView false, travelling false, focus still in the nav. The preceding main 14d9e3ee and standalone #1037 Chrome checks passed. Apply the single known-flake retry after the current full attempt completes, then read its result before merging the native stack.
