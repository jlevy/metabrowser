---
type: is
id: is-01m96ezphk5byzcfw2yc7w2k7k
title: Avoid importing softschema.validate during server lifespan when inventory_max_files is set in config.yml
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m0k5wh7jgr0dgs5y78kwwke1
hold: null
hold_until: null
created_at: 2026-12-06T19:58:37.105Z
updated_at: 2026-12-06T22:42:21.660Z
started_at: 2026-12-06T19:59:58.168Z
---
default_inventory_config() runs synchronously inside Starlette lifespan after Serving is printed and before Uvicorn accepts connections. When config.yml sets inventory_max_files, config_file.py imports softschema.validate.parse_yaml_text (~481-742 ms cold import). Parse and validate scalar runtime settings on the server hot path without importing softschema, while keeping full validation invariants, error handling, and CLI --settings behavior intact.

## Notes

Opened PR #1111 at head c7355f6ccc12c46f1a2c297f63a7205df40bd3aa; Review A and hosted CI running.
