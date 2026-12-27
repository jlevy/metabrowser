---
type: is
id: is-01mas897k39c7tk3hbnyv6w4wp
title: Contributors counts pull requests of a partly loaded list as if it were whole
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T13:22:45.475Z
updated_at: 2026-12-27T15:41:44.352Z
---
Found 2026-12-26 while fixing mb-uuta (metab, real CLI; on main too). With 100 of 1,200 pull requests saved, the contributors route answers open: 100, merged: 0 with pulls_limited: false, so a profile says '100 open, 0 merged'. Set pulls_limited and issues_limited in contributors.py while the list is not whole, and draw N+ without zeros. Pulse likewise does not read again when the list completes: it said '200+ opened' at 90 s for a list whole by 50 s.
