---
type: is
id: is-01mb7hwn4fmxjszytvszc5mk6s
title: "PR #1401 A2: Drop unused application_id pragma read from sqlite_catalog"
kind: task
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
created_at: 2027-01-01T02:40:01.166Z
updated_at: 2027-01-01T03:12:40.897Z
started_at: 2027-01-01T02:40:26.686Z
closed_at: 2027-01-01T03:12:40.897Z
close_reason: "Fixed in commit 44a01fe59edd62421517b24ce0da432afeb5ac99 on PR #1401"
resolution: null
duplicate_of: null
---
Review A suggestion (Low, optional) on PR #1401 (https://github.com/jlevy/metabrowser/pull/1401#pullrequestreview-6580654007): src/metabrowser/builtin_plugins/sqlite/reader.py:14-15,396,409 still queries PRAGMA application_id and returns 'application_id' in catalog(), even though no caller in src/ or tests/ reads catalog['application_id'] after fsqlite removal.
