---
type: is
id: is-01maqyr2zkth83hkqdkjag47r7
title: test_yaml_error_refusal_stream_and_mutation_paths fails when free disk space changes between two runs
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-26T01:16:52.083Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T01:16:53.209Z
closed_at: 2026-12-26T06:51:32.697Z
close_reason: Merged to main in https://github.com/jlevy/metabrowser/pull/1237 (05df6ab6b), 2026-12-26.
resolution: null
duplicate_of: null
---
Known flake. The test runs metab doctor twice, as JSON and as YAML, and compares every field, but each run measures the volume's free space: main 19312d51b failed unit (3.12, 2/2) with 90.6 GB against 90.5 GB (2026-12-26). Reproduced with a shrinking disk_usage. Fix: hold volume_free_bytes still for the comparison, as tests/test_doctor.py does; in https://github.com/jlevy/metabrowser/pull/1237.
