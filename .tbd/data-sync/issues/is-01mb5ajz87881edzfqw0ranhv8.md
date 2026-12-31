---
type: is
id: is-01mb5ajz87881edzfqw0ranhv8
title: "PR #1355 A10: Avoid double trailing period in require_sqlite_wal_safe and use os.geteuid() consistently"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-3802ffa6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb56qza14dwg2svv9r8v4k3v
hold: null
hold_until: null
review: null
created_at: 2026-12-31T05:53:54.950Z
updated_at: 2026-12-31T07:02:02.544Z
started_at: 2026-12-31T05:53:55.789Z
closed_at: 2026-12-31T07:02:02.544Z
close_reason: "Fixed in 45cc14194 (PR #1355 head 0602609ae); verified locally and in CI runs 52915724008 and 52915724171."
resolution: null
duplicate_of: null
---
Severity: Low (suggestion) | PR #1355 | Review A: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570514198
Locations: src/metabrowser/cache/mount_locality.py:553, 581, 710-715
