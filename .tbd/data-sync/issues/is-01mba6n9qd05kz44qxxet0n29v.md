---
type: is
id: is-01mba6n9qd05kz44qxxet0n29v
title: "Phase 2.2: Extend transparent bounded decompression to pinned Git revisions and PR trees"
kind: feature
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:29.068Z
updated_at: 2027-01-02T03:21:29.068Z
---
Teach git/tree_source.py (blob_logical_ext) and git/content_routes.py (git_revision_file, git_revision_raw, git_revision_kpress_render) to stream-decompress single-file compressed blobs through gz_io under shared resource bounds, closing the current tree-icon vs. binary-viewer mismatch on Git pins.
