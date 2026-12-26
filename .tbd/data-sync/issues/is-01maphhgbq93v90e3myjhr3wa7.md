---
type: is
id: is-01maphhgbq93v90e3myjhr3wa7
title: Switch View on GitHub split button to icon-only muted logo + dropdown placed beside item title/PR number
kind: task
status: closed
priority: 2
version: 4
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-25T12:06:50.486Z
updated_at: 2026-12-25T16:38:58.583Z
started_at: 2026-12-25T13:00:40.562Z
closed_at: 2026-12-25T16:38:58.583Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1229
resolution: null
duplicate_of: null
---
Change the View on GitHub split button (counterpartButton in src/metabrowser/static/plugin-sdk-views.js, .counterpart-group in src/metabrowser/static/styles.css) from [logo] GitHub | v to a clean, somewhat larger standard muted gray GitHub icon next to the same dropdown chevron ([logo] | v) with the same click, hover, tooltip, copy-link, and open-in-browser functionality.

Move it out of the far-right header corner so it sits directly beside the item being shown:
- Repo / folder / file pages (src/metabrowser/static/view-header.js, src/metabrowser/static/app.js): to the right of the repo name, folder name, or file name title.
- Pull request pages (src/metabrowser/builtin_plugins/github/pull-page.js): next to the PR number.
- Commits (src/metabrowser/static/git-panel.js), stacks (src/metabrowser/builtin_plugins/github/stack-page.js), pulls list (src/metabrowser/builtin_plugins/github/pulls-page.js), and repo tabs (src/metabrowser/builtin_plugins/folder/pulse-view.js, activity-view.js, contributors-view.js): to the right of the title.

Update docs/design-system.md, src/metabrowser/data/icons/icon-catalog.yaml and docs/design-system-icons.md (if icon size changes), tests/golden/cli-ui-counterpart.tryscript.md, and affected Chrome/DOM tests.

## Notes

PR #1229 (Stack #1230 layer 2/3, branch stack/ui-p2-counterpart-icon-inline, commit f8522f8ce). Verified locally: all 4 tryscript goldens passed, Chrome header/view-header/reading-column/activity/contributors/pulse/repo-pulse tests passed, ruff/biome/tsc/basedpyright/check_startup_scripts (222,765 B) passed. Guided review YAML attached. Next: wait for CI green and merge Stack #1230.
