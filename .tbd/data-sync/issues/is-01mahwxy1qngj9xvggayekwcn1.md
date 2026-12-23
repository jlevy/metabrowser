---
type: is
id: is-01mahwxy1qngj9xvggayekwcn1
title: Deduplicate cli-doctor.tryscript.md (~450 lines) and trim static-prose assertions in test_doctor.py
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-12-23-status-errors-and-compatibility-rigor.md
labels: []
dependencies: []
parent_id: is-01m7x1jaewjm2pnxm8dnmnqdtq
created_at: 2026-12-23T16:49:39.893Z
updated_at: 2026-12-23T16:49:39.893Z
---
tests/golden/cli-doctor.tryscript.md is 76% self-duplicated (two full ~240-line JSON dumps and three full text dumps). Keep one full text and one full JSON golden, slice error variants with jq/grep like the other 10 blocks in the same file, and remove redundant static-prose substring assertions from tests/test_doctor.py while keeping unit boundary coverage.
