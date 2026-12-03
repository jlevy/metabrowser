---
type: is
id: is-01m88eccxtthhtehhz0g0czp33
title: A Pulls stack's file row is replaced while test_github_pulls_stacks_chrome waits for its tooltip
kind: bug
status: in_progress
priority: 2
version: 8
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-11-25T04:10:51.622Z
updated_at: 2026-12-03T01:17:07.436Z
started_at: 2026-12-02T22:08:48.970Z
---
Seen once locally while building PR #821 (mb-vkhd/mb-85op/mb-lqkb), at load average about 360-475. tests/test_github_pulls_stacks_chrome.py failed the check 'a top-level changed file's row shows no tooltip while its name is whole': fileTips.whole.kept was false, so README.md's file row element under #106 was replaced during the tooltip wait. It passed one plain rerun, four reruns with a MutationObserver logging removals, three later runs, and CI, so the replacement was not caught in the act.
Candidate mechanisms to confirm or rule out: a scroll-triggered repaint in pull-files-view.js paintWindow, or a list repaint after the fixture's background pull-refresh landing during the wait. Done when the mechanism is named from evidence and either the repaint keeps the row element (if replacing it is a bug a user would see as a lost hover) or the test waits on the condition that makes the row stable.

## Notes

Recurrence on PR #1019 at b1b9ac577872435372e5b310f403253cc9bb06ce, CI run 46978497666, chrome (3.14t, 4/5), job 143812965969. The whole README.md row reports tip=README.md, cut=false, shown=null, kept=false. The narrow case reports cut=true, shown=README.md, kept=true. This matches the original replaced-row signature. The System-font preload fix leaves the default Clean-mode head identical, so this recurrence is outside that patch. The single targeted retry passed as job 143833993747 on attempt 2, and the aggregate CI run completed successfully. No tooltip code or assertion was changed.
