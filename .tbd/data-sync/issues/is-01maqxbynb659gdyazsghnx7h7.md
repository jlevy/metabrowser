---
type: is
id: is-01maqxbynb659gdyazsghnx7h7
title: Resolve a contributor whose newest commit is unpushed and older ones are pushed
kind: feature
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T00:52:45.867Z
updated_at: 2026-12-27T15:41:44.352Z
---
The pulse index keeps one sample commit per author, the newest, so GitHub cannot name an author with local commits (https://github.com/jlevy/metabrowser/pull/1237). Needs a second, origin-reachable sample per author: a bounded git rev-list of the tips without origin's refs, a second field through the author records and their merge, a PULSE_INDEX_SCHEMA_VERSION bump, and a cache key on origin's refs. plan-2026-12-14-repository-pulse-and-overview.md already asks for it.
