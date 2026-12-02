---
type: is
id: is-01m8ms6kdag15zsjcjzegyvywx
title: "PR #968 A2: Register the diff summary disclosure class"
kind: bug
status: closed
priority: 1
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8ms6hq2w3n7n5z57gbyevyh
hold: null
hold_until: null
created_at: 2026-11-29T23:10:49.257Z
updated_at: 2026-11-29T23:13:00.335Z
started_at: 2026-11-29T23:10:55.798Z
closed_at: 2026-11-29T23:13:00.335Z
close_reason: Fixed at b37473930e88e4386198c764db370c3424649fba. Test evidence and dispositions at https://github.com/jlevy/metabrowser/pull/968#issuecomment-7264287323
resolution: null
duplicate_of: null
---
High. tests/test_design_vocabulary.py:2175 and :2259 expect a single exact class assignment. Keep the check tied to the summary's disclosure class. https://github.com/jlevy/metabrowser/pull/968#pullrequestreview-6105283632
