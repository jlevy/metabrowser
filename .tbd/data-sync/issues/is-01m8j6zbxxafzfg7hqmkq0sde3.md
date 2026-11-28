---
type: is
id: is-01m8j6zbxxafzfg7hqmkq0sde3
title: Keep qualified Git tree imports off the unopened-tab path
kind: bug
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-28-shared-navigation-history.md
labels: []
dependencies: []
parent_id: is-01m8hsk0bzwxtsfvqgkar9p35w
created_at: 2026-11-28T23:13:48.988Z
updated_at: 2026-11-28T23:13:48.988Z
---
Git 2.56.1 CI detected that importing qualified read routing eagerly loads the Git tree reader for unopened GItHub tabs. Keep that reader behind qualified revision reads.
