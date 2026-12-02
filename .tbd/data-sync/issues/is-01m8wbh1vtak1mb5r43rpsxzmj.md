---
type: is
id: is-01m8wbh1vtak1mb5r43rpsxzmj
title: Keep external link preview pages inside the isolated native pane
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1017
    at: 2026-12-02T21:53:10.796Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8w0kr1rr414p0pz3ja464p6
hold: null
hold_until: null
review: null
created_at: 2026-12-02T21:45:47.126Z
updated_at: 2026-12-02T23:01:24.975Z
started_at: 2026-12-02T21:53:10.421Z
closed_at: 2026-12-02T23:01:24.975Z
close_reason: "Implemented and verified in Metabrowser PR #1017, merged into main at b4a96ca079ade9723a65853f00bd6816aff7a36e."
resolution: null
duplicate_of: null
---
An arbitrary external preview must not launch the default browser through unverified page navigation or present app-modal JavaScript dialogs. Keep same-origin navigation inside the temporary preview and retain the native Open in Browser action and existing known-site panes. Track the policy and regression checks as part of PR #1017.
