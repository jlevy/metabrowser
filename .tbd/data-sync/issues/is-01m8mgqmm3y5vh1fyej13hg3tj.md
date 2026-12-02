---
type: is
id: is-01m8mgqmm3y5vh1fyej13hg3tj
title: Treemap layout wall-time budget fails under shared-host contention
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
created_at: 2026-11-29T20:42:50.369Z
updated_at: 2026-11-29T20:42:50.369Z
---
On 2026-11-29, make verify PYTEST_WORKERS=4 reported tests/test_folder_treemap_layout_js.py::test_treemap_layout_behavior failing because the Node session laid out 800 cells in 68.51 ms against its unchanged 16 ms budget. The same test passed without a code change in an isolated rerun (0.15 s total pytest call duration). Host load during the broad run was 130–187. Measure and stabilize the timing evidence while preserving the production performance expectation; do not increase the budget without evidence. Discovered while validating mb-wdoq, whose production diff only changes overview header CSS.
