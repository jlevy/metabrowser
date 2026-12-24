---
type: is
id: is-01mahwxvzdjm0ztg4vfj2x9c6a
title: Stop silently swallowing future-format errors in config_file.py, serve.py, checkout_store.py, and event_log_route.py
kind: bug
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
review: null
created_at: 2026-12-23T16:49:37.772Z
updated_at: 2026-12-24T02:25:30.647Z
closed_at: 2026-12-24T02:25:30.647Z
close_reason: "Merged in Phase 3 formal stack #1180 (#1177, #1178, #1179) -> origin/main bf2e9ef"
resolution: null
duplicate_of: null
---
Audit and fix four silent format-mismatch swallows: check CONFIG_FORMAT on the non-portable fast path in config_file.py:478-484; log/surface NewerFormatError instead of silent swallow in cli/serve.py:466-475 (recent_targets.record_quietly); preserve FutureLayoutFormatError as a typed compatibility refusal instead of fetch_failed/None in checkout_store.py:288,365 and github/checkout.py:212,266,376; report skipped foreign-version (v != 1) lines in event_log_route.py:227,622.
