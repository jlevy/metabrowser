---
type: is
id: is-01masqm10wwrpgxkx3hrmezd8q
title: "Activity: do not say GitHub sources are not loaded yet while nobody is signed in"
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T17:50:47.836Z
updated_at: 2026-12-27T15:41:44.352Z
---
From review B of PR 1255 (finding B3, the part left after its fix).

PR 1255 makes Activity's Issues source answer `failed` with the outcome of the Issues catalog's last refresh when nothing is saved (`issue_list_stamp`), as the Pull requests source does. While nobody is signed in and nothing has asked for Issues or pull requests (no Issues tab, no search), neither catalog has a refresh stamp, so both sources answer `pending` / `not_cached`. The feed then says "Issues not loaded yet." under a bar that says "Local Git only — sign in with gh for PR and GitHub activity", although nothing will load them until someone signs in. The "nobody signed in" case of `tests/dom/activity-session.js` pins that text.

Fix, one of: have the GitHub sources answer `failed` / `not_logged_in` while the account check or the activity refresh says nobody is signed in, or have `describeActivityView` (`builtin_plugins/folder/activity-model.js`) fold pending GitHub sources into the bar's sign-in sentence while `ghSignedOut`. The second needs the model to know which sources are GitHub's, which B4's `kinds`, or a source's provider in `SourceCoverage`, would give it.
