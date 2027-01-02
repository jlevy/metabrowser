---
type: is
id: is-01mba6n6sytp6j49h7x89kd1pd
title: "Phase 1.1: Unified five-codec registry in gz_io.py, backports.zstd dependency, and archive-exclusion guard"
kind: feature
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
delegate: antigravity-c58f1608@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mba6n7e4yktrg9bv33mpnp74
  - type: blocks
    target: is-01mba6n80x5tcs5yzds8m8c043
  - type: blocks
    target: is-01mba6n8jek4pwrp2rek933q5e
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:21:26.077Z
updated_at: 2027-01-02T03:29:01.005Z
started_at: 2027-01-02T03:22:02.653Z
closed_at: 2027-01-02T03:29:01.005Z
close_reason: Implemented five-codec CompressionCodec registry (.gz, .zst, .zlib, .bz2, .xz), backports.zstd==1.9.0 lock + supply-chain review, check_plugin_deps backport support, and stacked-suffix archive-exclusion guard in gz_io.py and file_extensions.py.
resolution: null
duplicate_of: null
---
Refactor gz_io.py into a CompressionCodec registry supporting .gz, .zst, .zlib, .bz2, and .xz under unified compressed-input, decompressed-output, and CPU bounds. Add backports.zstd>=1.9.0; python_version < '3.14' with SUPPLY-CHAIN-SECURITY.md review and check_plugin_deps.py backport handling aligned with PR #1405. Enforce single-file stacked-suffix guard excluding container archives (.tar.*, .zip.*), bare single-suffix files, and double-compressed paths.
