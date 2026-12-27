---
type: is
id: is-01marckb3bg46d0xc1jfe3gmxh
title: Stop reading a plugin_error body as a GitHub source's answer
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T05:18:56.619Z
updated_at: 2026-12-27T15:41:44.352Z
---
Found 2026-12-26 (test and real browser), on main too: plugin_loader/static_assets.py answers a raising route with HTTP 200 and a plugin_error body, and the GitHub projection sources take it for an answer, so the rows are blank with no notice and no Retry.
