---
type: is
id: is-01mbapvv65cpe6qsyzjegh5c9m
title: "PR #1463 E1: _uncompressed_size_cached omits inode and ctime, allowing same-size same-mtime replacement to bypass /raw validation"
kind: bug
status: open
priority: 1
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels: []
dependencies: []
parent_id: is-01mbaptm0184tz1dtmnqs13fe7
created_at: 2027-01-02T08:04:40.772Z
updated_at: 2027-01-02T08:04:40.772Z
---
PR #1463 Review E (https://github.com/jlevy/metabrowser/pull/1463#pullrequestreview-6588931616)
Severity: High
Locations: gz_io.py:702-720, server.py:6084-6095, source.py:332-335
