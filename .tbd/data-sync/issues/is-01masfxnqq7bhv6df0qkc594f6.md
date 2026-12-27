---
type: is
id: is-01masfxnqq7bhv6df0qkc594f6
title: Reset saved data can fail with 'Directory not empty' on a busy store
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-26T15:36:15.351Z
updated_at: 2026-12-27T15:41:44.352Z
---
25 of 49 clears with 20,000 payload files while another server writes; happens without mb-52ra too. A retry within the clear's deadline would do.
