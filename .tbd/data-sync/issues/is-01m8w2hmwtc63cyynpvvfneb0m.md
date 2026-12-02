---
type: is
id: is-01m8w2hmwtc63cyynpvvfneb0m
title: Hold the cache lease for plugin workers that inherit an open path
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-cache-cleanup-cli.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8tqbmhvtrxqb1fkasgrtp3h
hold: null
hold_until: null
created_at: 2026-12-02T19:08:49.432Z
updated_at: 2026-12-02T19:09:10.676Z
started_at: 2026-12-02T19:09:10.675Z
---
The cache worker helper must carry leases already held by its caller across server shutdown, including workers that close over a cache path and never reopen the cache themselves. Keep removal fenced until the worker exits.
