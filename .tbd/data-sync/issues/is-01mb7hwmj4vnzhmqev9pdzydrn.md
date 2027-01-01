---
type: is
id: is-01mb7hwmj4vnzhmqev9pdzydrn
title: "PR #1401 A1: Fix SQLite call site and trigger in arch-browser-shell.md Asset Loading Tiers table"
kind: bug
status: closed
priority: 3
version: 3
delegate: antigravity-9fd5073d@spud10.local
labels: []
dependencies: []
parent_id: is-01mb7h5tz3vz79v58emnwcnnq1
hold: null
hold_until: null
review: null
created_at: 2027-01-01T02:40:00.579Z
updated_at: 2027-01-01T03:12:40.884Z
started_at: 2027-01-01T02:40:26.194Z
closed_at: 2027-01-01T03:12:40.884Z
close_reason: "Fixed in commit 44a01fe59edd62421517b24ce0da432afeb5ac99 on PR #1401"
resolution: null
duplicate_of: null
---
Review A (Low) on PR #1401 (https://github.com/jlevy/metabrowser/pull/1401#pullrequestreview-6580654007): docs/project/architecture/arch-browser-shell.md:416 attributes mb.plugins.load('table') to builtin_plugins/sqlite/index.js and only mentions a table's address, whereas sdk.plugins.load('table') is called in mountOverview (database overview) and mountTableView (table address) in builtin_plugins/sqlite/tables-view.js, and the SQLite plugin itself loads on demand via loadPluginsForKind in plugin-sdk.js.
