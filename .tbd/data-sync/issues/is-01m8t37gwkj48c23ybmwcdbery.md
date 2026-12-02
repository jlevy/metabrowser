---
type: is
id: is-01m8t37gwkj48c23ybmwcdbery
title: "CI flake: Diff summary paint samples a running theme transition"
kind: bug
status: in_progress
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8sfws6p3xkv7d7faaqp3rvd
hold: null
hold_until: null
created_at: 2026-12-02T00:42:17.362Z
updated_at: 2026-12-02T00:54:51.929Z
started_at: 2026-12-02T00:52:19.567Z
---
Main run 46768363833 (a19555fae), Chrome 3.12 shard 1, hit tests/test_changed_file_rows_chrome.py:497. In the dark-theme commit summary the words and file-count shared an interpolated oklab color, while the status counts were already at their tokens. The paint probe waits for one snapshot of transitions, which can be replaced when restoring and switching the theme between checks. Recheck while the relevant transitions settle or use reduced motion for this steady-paint assertion.

## Notes

The only failed main shard passed on the authorized rerun. Main run 46768363833 attempt 2 is green. A focused test-only candidate in branch codex/settle-diff-summary-paint samples the steady ink with the shell theme animation gate off, then restores the original theme and animation setting. The exact previously failing Chrome test passed in 30.72 seconds. The follow-up remains separate from release feature PRs.
