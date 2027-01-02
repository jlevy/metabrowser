---
type: is
id: is-01mba6n7e4yktrg9bv33mpnp74
title: "Phase 1.2: Non-eager compressed previews, generalized /raw passthrough & raw-bytes download, and plugin boundaries"
kind: feature
status: open
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies:
  - type: blocks
    target: is-01mba6n80x5tcs5yzds8m8c043
  - type: blocks
    target: is-01mba6n8jek4pwrp2rek933q5e
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:26.724Z
updated_at: 2027-01-02T03:21:27.885Z
---
Remove eager upfront artifact.logical_size scan in server.py _api_file_impl so bounded previews stream in a single pass and huge compressed files open immediately. Unify ArtifactCompressionError handling across codecs. Generalize /raw Content-Encoding passthrough (gzip, zstd) and add ?raw=1 and &download=1 escape hatch. Guard table_source._local_path for compressed files, enable single-file SoftSchema Record/Schema views on compressed records, and route agents/.jsonl.zst through ArtifactPath.
