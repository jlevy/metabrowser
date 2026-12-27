---
type: is
id: is-01mas1s6n9yxt8180vv3kv3m43
title: A sixth tab of one server never finishes loading
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T11:29:08.777Z
updated_at: 2026-12-27T15:41:44.352Z
---
Review, 2026-12-26 (real browser, on main too): in one browser profile the sixth tab of one server never finishes loading, most likely because each tab holds an event stream and the browser allows six connections to a host over HTTP/1.1. Sharing one stream between tabs would remove it.
