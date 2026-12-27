---
type: is
id: is-01m8q4j61mp1kdfw7b947sk03m
title: "gui-demo: render time and take disk use"
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
labels: []
dependencies:
  - type: blocks
    target: is-01m8q4j9qgexfz4p89pz55607v
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
created_at: 2026-11-30T21:07:51.979Z
updated_at: 2026-12-27T15:42:12.137Z
closed_at: 2026-11-30T22:13:22.398Z
close_reason: "Render draws in 4 Chrome windows: capture of the 25 s framed take 107 s (screenshot encode 340 s summed over workers), was over 600 s. Takes drop frames whose decoded picture repeats: 850-880 MB delivered, 295-344 MB kept (9a48814ac)."
resolution: null
duplicate_of: null
---
A 26 s native take of 1,487 JPEG frames took over 10 minutes to render, and a take's frames are about 900 MB. Measure where render time goes (hashing, damage decoding under zoom, stage seeks), fix the dominant cost, and record the measurement beside the constant. Keep takes bounded on disk (drop byte-identical frames at capture, or prune after a passing verify), with the policy documented.
