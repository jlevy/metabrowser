---
type: is
id: is-01mba6n8jek4pwrp2rek933q5e
title: "Phase 1.4: Parameterized five-codec tests, agent .jsonl.zst alignment, goldens, docs, and make verify"
kind: task
status: open
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies:
  - type: blocks
    target: is-01mba6n94v31222p4k0k8wtexf
  - type: blocks
    target: is-01mba6n9qd05kz44qxxet0n29v
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:27.885Z
updated_at: 2027-01-02T03:21:29.068Z
---
Parameterize tests/test_gzip_transparency.py across all five codecs plus focused zstd, bomb/truncation/trailing-byte, archive-exclusion, non-eager preview, /raw?raw=1, SQLite boundary, and single-file SoftSchema tests. Update agent synthetic home/goldens, docs/reference-files.md, tests/test_user_guide_values.py, architecture docs, and pass make verify.
