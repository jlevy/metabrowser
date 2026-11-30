---
type: is
id: is-01m8mzxrt4x1dha1wzc8gh2cqd
title: Make native YAML parsing a safe package default
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwjx1z7rpzb8emdknjxk1
hold: null
hold_until: null
created_at: 2026-11-30T01:08:19.869Z
updated_at: 2026-11-30T01:50:48.073Z
started_at: 2026-11-30T01:50:48.072Z
---
The normal Metabrowser package should select native YAML parsing on supported ordinary CPython without breaking the install on free-threaded or other Python builds. Universe People returned 577 rows in 23 seconds with the native parser and 52 seconds with the pure parser on the same machine.

Pinned ruamel.yaml.clib 0.2.15 has no free-threaded wheel. An isolated source build on macOS arm64 CPython 3.14.7t fails in _ruamel_yaml.c on __pyx_vectorcallfunc. Standard dependency environment markers cannot select the regular CPython ABI alone while PEP 780 is draft. An unconditional pin fails before SoftSchema can fall back.

Evaluate upstream ABI-compatible parser packaging and verify the supported Python and platform install matrix, parser semantics, and normal install acceleration on Universe before promoting a package dependency. Keep the supported accelerated uv install path available meanwhile.
