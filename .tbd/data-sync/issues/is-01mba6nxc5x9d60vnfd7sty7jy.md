---
type: is
id: is-01mba6nxc5x9d60vnfd7sty7jy
title: "Decision: Non-eager api_file sizing without trusting Zstd Frame_Content_Size headers"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels:
  - decision
dependencies: []
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:49.188Z
updated_at: 2027-01-02T03:21:49.188Z
---
Tentative choice implemented in Phase 1: remove mandatory upfront artifact.logical_size scan on /api/file across all codecs; compute exact size_uncompressed in the single read pass whenever EOF fits inside the preview window, and omit size_uncompressed (showing on-disk compressed size + truncated preview notice) for huge compressed files. Avoid relying on Zstd Frame_Content_Size as authoritative size_uncompressed because it is optional, untrusted, and only covers frame 1 of multi-frame streams. Alternative: expose header Frame_Content_Size as an approximate hint. Accountable decider: Joshua Levy. Review after Phase 1.
