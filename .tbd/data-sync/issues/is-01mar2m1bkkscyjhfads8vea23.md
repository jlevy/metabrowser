---
type: is
id: is-01mar2m1bkkscyjhfads8vea23
title: Contributors past the first 20 unresolved commits may never be asked about
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T02:24:33.651Z
updated_at: 2026-12-27T15:41:44.352Z
---
By reading and a browserless check, 2026-12-26, the same on main. A batch takes the first 20 rows lacking an answer. When 20 or more of them have unpushed sample commits, the same 20 are collected every time and later rows are never asked. The envelope does not say which commits GitHub answered absent.
