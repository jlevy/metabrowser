---
type: is
id: is-01m8raz76s09b0ydf31z1sxnrf
title: Diagnose an intermittent startup-pairs fixture disconnect
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
created_at: 2026-12-01T08:19:05.048Z
updated_at: 2026-12-01T08:19:05.048Z
---
The superseded 3d33da0b9 exact full run on local free-threaded CPython failed tests/test_startup_pairs.py::test_a_run_refuses_a_file_that_already_holds_records once. Its fixture HTTP server closed its connection after the redirect while testing the reusable empty-record path. The same unchanged case passed in isolation in 2.49 s on the current test-only audit build. Preserve the original refusal and timing assertions. Capture the server exit, stderr and readiness state if it recurs before altering any timeout or runner contract.
