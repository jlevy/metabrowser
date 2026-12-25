---
type: is
id: is-01m8j6zbxxafzfg7hqmkq0sde3
title: Keep qualified Git tree imports off the unopened-tab path
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hsk0bzwxtsfvqgkar9p35w
created_at: 2026-11-28T23:13:48.988Z
updated_at: 2026-12-25T01:49:47.808Z
closed_at: 2026-11-29T05:04:12.667Z
close_reason: "Verified on #940 at 0bf6150b. Independent follow-up I, posted tbd dispositions, exact Linux CI and macOS CI passed."
resolution: null
duplicate_of: null
---
Git 2.56.1 CI detected that importing qualified read routing eagerly loads the Git tree reader for unopened GItHub tabs. Keep that reader behind qualified revision reads.
