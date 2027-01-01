---
type: is
id: is-01mb7fqq165s4y4cd14n65h6rh
title: Remove built-in fsqlite plugin while keeping basic SQLite support
kind: task
status: closed
priority: 2
version: 4
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
child_order_hints:
  - is-01mb7h5tz3vz79v58emnwcnnq1
hold: null
hold_until: null
review: null
created_at: 2027-01-01T02:02:22.117Z
updated_at: 2027-01-01T03:31:46.961Z
started_at: 2027-01-01T02:02:32.840Z
closed_at: 2027-01-01T03:31:46.961Z
close_reason: "Merged to main in PR #1401 (65cea44b1ee50de84fd9b3c822e00538813c6b18); post-merge main CI (53080780891) and macOS app (53080780735) green"
resolution: null
duplicate_of: null
---
Remove the immature built-in fsqlite store plugin (src/metabrowser/builtin_plugins/fsqlite/), its dedicated tests/goldens/fixtures, and core/sqlite coupling while preserving all basic SQLite browsing (builtin_plugins/sqlite + sqlite_access) and generic folder_marker/json_value_prefix SDK matchers.
