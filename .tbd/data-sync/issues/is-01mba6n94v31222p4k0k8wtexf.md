---
type: is
id: is-01mba6n94v31222p4k0k8wtexf
title: "Phase 2.1: Align SoftSchema folder Table collections with compressed records"
kind: feature
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:28.474Z
updated_at: 2027-01-02T03:21:28.474Z
---
After PR #1441 merges, add a small upstream first-party softschema update (CollectionFile logical path / bounded unknown decoded size) so list_files stays O(stat), then update builtin_plugins/softschema (offer.py, indexer.py, source.py, pinned_reader.py) to index and browse compressed .md/.yaml/.json records in folder Table view.
